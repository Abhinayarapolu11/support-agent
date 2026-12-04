"""Generate data/customers.json and data/CUSTOMERS.md (made-up demo customers).

Run from the repo root:  backend\\.venv\\Scripts\\python backend\\scripts\\gen_customers.py

The seven hand-written demo customers (C001-C007) are kept exactly as they are and stay the
"featured" ones in the sign-in picker. Customers C008+ are generated with a fixed seed, so the
output is the same on every run. Each generated customer is either a planned edge case (dates
and amounts placed right on a policy boundary, relative to Settings.demo_today) or an ordinary
account with a year of invoices. All names, emails and card digits are fictional; emails use
the reserved example.com / example.org / example.net domains.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"
TODAY = date(2026, 12, 1)          # must match Settings.demo_today
SEED = 20261201
FEATURED = {f"C00{i}" for i in range(1, 8)}

FIRST = ["Aiden", "Beatriz", "Callum", "Dalia", "Emeka", "Freya", "Gustavo", "Hana", "Idris",
         "Juno", "Kofi", "Lena", "Mateo", "Nadia", "Oskar", "Priya", "Quinn", "Rosa", "Sami",
         "Tess", "Umar", "Vera", "Wes", "Ximena", "Yusuf", "Zara", "Anouk", "Bram", "Chiara",
         "Dmitri", "Elif", "Farid", "Greta", "Hugo", "Ines", "Jonah", "Kaia", "Luca", "Maren",
         "Nico", "Odile", "Pavel", "Rhea", "Soren", "Tamsin", "Uma", "Viktor", "Willa", "Yara",
         "Zane", "Amara", "Bodhi", "Cyra", "Darius", "Esme", "Flynn"]
LAST = ["Abbott", "Barros", "Castell", "Dunmore", "Eze", "Falk", "Grieve", "Haddad", "Ibarra",
        "Jansen", "Kowal", "Lindqvist", "Moreau", "Nakamura", "Oyelaran", "Petrov", "Quaye",
        "Rasmussen", "Sato", "Thorne", "Urquhart", "Valdez", "Whitlock", "Xu", "Yilmaz",
        "Zielinski", "Achebe", "Brandt", "Cortez", "Delacroix", "Ekwueme", "Fontaine", "Gallo",
        "Holm", "Iyer", "Jaramillo", "Kincaid", "Laurent", "Mbeki", "Novak", "Okafor", "Pires",
        "Rinaldi", "Strand", "Tanaka", "Ueda", "Varga", "Wexler", "Yoon", "Zamora"]
DOMAINS = ["example.com", "example.org", "example.net"]


@dataclass
class Plan:
    """One generated customer's shape. `note` goes to CUSTOMERS.md only, never to the JSON."""
    tier: str
    note: str
    seats: int | None = None
    billing_day: int | None = None            # day of month invoices are issued
    months: int = 12                           # how many monthly invoices to keep
    amount: str | None = None                  # override the latest invoice amount
    latest_status: str = "paid"
    latest_refunded: bool = False
    void_one: bool = False                     # one older invoice is void
    refunded_older: bool = False               # one older invoice was refunded
    contract_status: str = "active"
    billing_status: str = "ok"
    locked: bool = False
    cancel_at_period_end: bool = False
    end_date: date | None = None               # contract end, default a year from start
    annual: bool = False                       # Pro billed yearly: one invoice of 12 x price
    extra: dict = field(default_factory=dict)


def day_on_or_before(day: int, ref: date) -> date:
    """The latest date with day-of-month `day` that is on or before `ref`."""
    y, m = ref.year, ref.month
    while True:
        try:
            d = date(y, m, day)
        except ValueError:                      # e.g. 31 in a 30-day month
            d = None
        if d is not None and d <= ref:
            return d
        m -= 1
        if m == 0:
            y, m = y - 1, 12


def months_back(d: date, n: int, day: int) -> date:
    y, m = d.year, d.month - n
    while m <= 0:
        y, m = y - 1, m + 12
    for dd in (day, 30, 29, 28):
        try:
            return date(y, m, dd)
        except ValueError:
            continue
    raise ValueError(d)


# Planned edge cases. Each one sits on a policy boundary so the rules engine can be checked
# from the chat: refund windows (Pro 14 days, Enterprise 30), the Enterprise approval line
# ($2,000) and cap ($5,000), unpaid / void / already-refunded invoices, contract states.
EDGE: list[Plan] = [
    Plan("pro", "Latest invoice 13 days old: refund allowed (inside the 14-day window)", billing_day=18),
    Plan("pro", "Latest invoice exactly 14 days old: refund allowed (last day of the window)", billing_day=17),
    Plan("pro", "Latest invoice 15 days old: refund denied (one day outside the window)", billing_day=16),
    Plan("pro", "Billed yearly: one $348 invoice 5 days old, refund allowed", annual=True, billing_day=26),
    Plan("pro", "Billed yearly: $348 invoice 40 days old, outside the window", annual=True, billing_day=22,
         extra={"annual_month": 10}),
    Plan("pro", "Latest invoice already refunded: second refund denied", billing_day=24, latest_refunded=True),
    Plan("pro", "Latest invoice void: nothing to refund", billing_day=25, latest_status="void"),
    Plan("pro", "Past due: unpaid latest invoice, refunds and plan changes on hold", billing_day=20,
         latest_status="unpaid", contract_status="past_due", billing_status="past_due"),
    Plan("pro", "Cancellation already scheduled for the end of the term", billing_day=27, cancel_at_period_end=True),
    Plan("pro", "At the Pro seat limit (25 seats): good upgrade-to-Enterprise case", seats=25, billing_day=21),
    Plan("pro", "Contract expired last month: refunds not available", billing_day=10,
         contract_status="expired", end_date=date(2026, 11, 10), months=6),
    Plan("pro", "Account locked: any account request goes to a person", billing_day=23, locked=True),
    Plan("pro", "Contract ends in 2 weeks: renewal questions", billing_day=15, end_date=date(2026, 12, 15)),
    Plan("enterprise", "Latest invoice 30 days old: refund allowed (last day of the window)", billing_day=1, amount="1500.00",
         extra={"latest_date": date(2026, 11, 1)}),
    Plan("enterprise", "Latest invoice 31 days old: refund denied", billing_day=31, amount="1500.00",
         extra={"latest_date": date(2026, 10, 31)}),
    Plan("enterprise", "Latest invoice $1,999.00: refund allowed without approval", billing_day=19, amount="1999.00"),
    Plan("enterprise", "Latest invoice $2,000.00: exactly on the line, no approval needed", billing_day=19, amount="2000.00"),
    Plan("enterprise", "Latest invoice $2,000.01: needs billing-team approval", billing_day=18, amount="2000.01"),
    Plan("enterprise", "Latest invoice $4,800.00: needs approval, under the $5,000 cap", billing_day=14, amount="4800.00"),
    Plan("enterprise", "Latest invoice $5,000.00: at the cap, needs approval", billing_day=14, amount="5000.00"),
    Plan("enterprise", "Latest invoice $7,250.00: over the $5,000 cap, refund denied", billing_day=12, amount="7250.00"),
    Plan("enterprise", "Past due with an unpaid invoice", billing_day=5, latest_status="unpaid",
         contract_status="past_due", billing_status="past_due"),
    Plan("enterprise", "Cancellation scheduled (30 days notice already given)", billing_day=8, cancel_at_period_end=True),
    Plan("enterprise", "Contract expired in September", billing_day=3, contract_status="expired",
         end_date=date(2026, 9, 30), months=9),
    Plan("enterprise", "One older invoice was refunded, one is void", billing_day=11, refunded_older=True, void_one=True),
    Plan("free", "Free plan at the 3-seat limit", seats=3),
    Plan("free", "Free plan, contract expired (inactive workspace)", contract_status="expired",
         end_date=date(2026, 8, 31)),
    Plan("free", "Free plan, locked after too many sign-in attempts", locked=True),
]

ORDINARY_MIX = ["pro"] * 14 + ["enterprise"] * 6 + ["free"] * 5


def build_customer(n: int, plan: Plan, rng: random.Random, used_names: set[str]) -> dict:
    while True:
        first, last = rng.choice(FIRST), rng.choice(LAST)
        if (first, last) not in used_names:
            used_names.add((first, last))
            break
    email = f"{first.lower()}.{last.lower()}@{DOMAINS[n % 3]}"
    tier = plan.tier
    seats = plan.seats or {"free": rng.randint(1, 3), "pro": rng.randint(2, 24),
                           "enterprise": rng.randint(30, 400)}[tier]
    billing_day = plan.billing_day or rng.randint(1, 28)

    # Contract: started 1-3 years ago on the billing day; one-year terms renewing yearly.
    start = months_back(TODAY, rng.choice([12, 18, 24, 30]), min(billing_day, 28))
    end = plan.end_date or date(TODAY.year + (1 if (start.month, start.day) <= (TODAY.month, TODAY.day) else 0),
                                start.month, start.day) - timedelta(days=1)
    renewal = None if plan.contract_status == "expired" else end + timedelta(days=1)

    invoices: list[dict] = []
    if tier != "free":
        rate = {"pro": None, "enterprise": rng.choice([18, 20, 22, 25])}[tier]
        monthly = "29.00" if tier == "pro" else f"{seats * rate:.2f}"
        latest = plan.extra.get("latest_date") or day_on_or_before(billing_day, min(TODAY, end))
        if plan.annual:
            month = plan.extra.get("annual_month", 11)
            latest = date(2026, month, billing_day)
            dates, amounts = [latest, date(2025, month, billing_day)], ["348.00", "348.00"]
        else:
            dates = [months_back(latest, i, latest.day) for i in range(plan.months)]
            dates = [d for d in dates if d >= start]
            amounts = [monthly] * len(dates)
        if plan.amount:
            amounts[0] = plan.amount
        prefix = 100 + n
        for i, (d, amt) in enumerate(zip(dates, amounts)):
            status, refunded = "paid", False
            if i == 0:
                status, refunded = plan.latest_status, plan.latest_refunded
            elif plan.void_one and i == 3:
                status = "void"
            elif plan.refunded_older and i == 2:
                refunded = True
            elif plan.contract_status == "past_due" and i == 1:
                status = "unpaid"
            invoices.append({"invoice_id": f"INV-{prefix:03d}{i + 1:02d}", "amount_usd": amt,
                             "date": d.isoformat(), "status": status, "refunded": refunded})

    return {
        "customer_id": f"C{n:03d}",
        "name": f"{first} {last}",
        "email": email,
        "card_last4": f"{rng.randint(0, 9999):04d}",
        "tier": tier,
        "seats": seats,
        "billing_status": plan.billing_status,
        "locked": plan.locked,
        "contract": {"status": plan.contract_status, "start_date": start.isoformat(),
                     "end_date": end.isoformat(),
                     "renewal_date": renewal.isoformat() if renewal else None,
                     "cancel_at_period_end": plan.cancel_at_period_end},
        "invoices": invoices,
    }


def ordinary_plans(rng: random.Random) -> list[Plan]:
    out = []
    for tier in ORDINARY_MIX:
        months = rng.choice([6, 9, 12, 12, 12])
        out.append(Plan(tier, "Ordinary account with a history of paid invoices", months=months,
                        billing_day=rng.choice([2, 4, 6, 7, 9, 13]) if tier != "free" else None))
    rng.shuffle(out)
    return out


def dump(customers: list[dict]) -> str:
    """One field per line, contract and each invoice on one line (same style as the originals)."""
    blocks = []
    for c in customers:
        lines = [f'      "{k}": {json.dumps(v)}' for k, v in c.items() if k not in ("contract", "invoices")]
        lines.append(f'      "contract": {json.dumps(c["contract"])}')
        if c["invoices"]:
            inv = ",\n".join(f"        {json.dumps(i)}" for i in c["invoices"])
            lines.append(f'      "invoices": [\n{inv}\n      ]')
        else:
            lines.append('      "invoices": []')
        blocks.append("    {\n" + ",\n".join(lines) + "\n    }")
    return '{\n  "customers": [\n' + ",\n".join(blocks) + "\n  ]\n}\n"


def main() -> None:
    raw = json.loads((DATA / "customers.json").read_text(encoding="utf-8"))
    originals = [c for c in raw["customers"] if c["customer_id"] in FEATURED]
    for c in originals:
        c["featured"] = True
    rng = random.Random(SEED)
    used = {tuple(c["name"].split(" ", 1)) for c in originals}
    plans = EDGE + ordinary_plans(rng)
    generated, notes = [], []
    for i, plan in enumerate(plans):
        c = build_customer(8 + i, plan, rng, used)
        generated.append(c)
        notes.append((c, plan.note))
    customers = originals + generated
    (DATA / "customers.json").write_text(dump(customers), encoding="utf-8")

    md = ["# Demo customers", "",
          "Made-up data. Generated by `backend/scripts/gen_customers.py` (fixed seed); do not edit by hand.",
          f"Dates are relative to the demo date {TODAY.isoformat()}. Sign in by giving the email and the card's last 4 digits.",
          "", "C001-C007 are the hand-written demo people shown in the sign-in picker.", "",
          "| ID | Name | Email | Card | Plan | Seats | Invoices | What it tests |",
          "|---|---|---|---|---|---|---|---|"]
    for c in originals:
        md.append(f"| {c['customer_id']} | {c['name']} | {c['email']} | {c['card_last4']} | {c['tier']} | "
                  f"{c['seats']} | {len(c['invoices'])} | Featured demo person |")
    for c, note in notes:
        md.append(f"| {c['customer_id']} | {c['name']} | {c['email']} | {c['card_last4']} | {c['tier']} | "
                  f"{c['seats']} | {len(c['invoices'])} | {note} |")
    (DATA / "CUSTOMERS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    n_inv = sum(len(c["invoices"]) for c in customers)
    print(f"customers={len(customers)} invoices={n_inv} edge={len(EDGE)} ordinary={len(plans) - len(EDGE)}")


if __name__ == "__main__":
    main()

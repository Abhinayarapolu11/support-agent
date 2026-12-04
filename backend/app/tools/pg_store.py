"""Customers, invoices and tickets in Postgres, with the same methods as CustomerStore.

Filled from data/customers.json the first time; after that the database is the truth, so refunds and
plan changes survive a restart. Reconnects once when the connection has gone stale (Neon closes idle ones).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, TypeVar

import psycopg
from psycopg.rows import dict_row

from app.domain import Customer, Ticket
from app.tools.impl import ToolFailure
from app.tools.store import MAX_TICKET_CHARS

T = TypeVar("T")

_SETUP = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id text PRIMARY KEY,
    name text NOT NULL,
    email text NOT NULL,
    card_last4 text NOT NULL,
    tier text NOT NULL,
    seats int NOT NULL,
    billing_status text NOT NULL,
    locked boolean NOT NULL,
    featured boolean NOT NULL,
    contract_status text NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    renewal_date date,
    cancel_at_period_end boolean NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS customers_email ON customers (lower(email));
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id text PRIMARY KEY,
    customer_id text NOT NULL REFERENCES customers ON DELETE CASCADE,
    amount_usd numeric(12, 2) NOT NULL,
    date date NOT NULL,
    status text NOT NULL,
    refunded boolean NOT NULL
);
CREATE INDEX IF NOT EXISTS invoices_customer ON invoices (customer_id);
CREATE TABLE IF NOT EXISTS tickets (
    id bigserial PRIMARY KEY,
    customer_id text,
    reason text NOT NULL,
    summary text NOT NULL,
    priority text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""

_CONTRACT = ("start_date", "end_date", "renewal_date", "cancel_at_period_end")
_CUSTOMER = ("customer_id", "name", "email", "card_last4", "tier", "seats", "billing_status", "locked",
             "featured", "contract_status", *_CONTRACT)
_INVOICE = ("invoice_id", "customer_id", "amount_usd", "date", "status", "refunded")


def _insert(table: str, columns: tuple[str, ...]) -> str:
    values = ", ".join(f"%({c})s" for c in columns)
    return f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({values}) ON CONFLICT DO NOTHING"


class PgCustomerStore:
    def __init__(self, dsn: str, seed: Path) -> None:
        self._dsn = dsn
        self._seed = seed
        self._conn: psycopg.Connection | None = None
        conn = self._connect()
        conn.execute(_SETUP)
        self._fill(conn)

    # Queries are short and run on the event loop, like the vector search. The limits keep a stuck
    # database from freezing every chat; move them to a thread if the database is ever far away.
    def _connect(self) -> psycopg.Connection:
        self._conn = psycopg.connect(self._dsn, autocommit=True, row_factory=dict_row, connect_timeout=5)
        self._conn.execute("SET statement_timeout = '3s'")
        return self._conn

    def _run(self, op: Callable[[psycopg.Connection], T]) -> T:
        try:
            conn = self._conn if self._conn is not None and not self._conn.closed else self._connect()
            try:
                return op(conn)
            except psycopg.OperationalError:
                conn.close()
                return op(self._connect())
        except psycopg.Error as exc:
            raise ToolFailure("UPSTREAM_ERROR", "The customer database is unavailable.", True) from exc

    def _rows(self, sql: str, params: tuple = ()) -> list[dict]:
        return self._run(lambda conn: conn.execute(sql, params).fetchall())

    def _write(self, sql: str, params: tuple) -> None:
        self._run(lambda conn: conn.execute(sql, params))

    def _fill(self, conn: psycopg.Connection) -> None:
        """Add the demo customers that are not there yet. Existing rows are left alone."""
        customers = [Customer.model_validate(c)
                     for c in json.loads(self._seed.read_text(encoding="utf-8"))["customers"]]
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(_insert("customers", _CUSTOMER), [
                {**c.model_dump(exclude={"contract", "invoices"}), "contract_status": c.contract.status,
                 **c.contract.model_dump(include=set(_CONTRACT))} for c in customers])
            cur.executemany(_insert("invoices", _INVOICE), [
                {**i.model_dump(), "customer_id": c.customer_id} for c in customers for i in c.invoices])

    def reset(self) -> None:
        """Put the demo data back as it started, and delete all tickets."""
        def op(conn: psycopg.Connection) -> None:
            with conn.transaction():
                conn.execute("TRUNCATE customers, invoices, tickets RESTART IDENTITY")
                self._fill(conn)

        self._run(op)

    def _customer(self, where: str, value: str) -> Customer | None:
        rows = self._rows(f"SELECT * FROM customers WHERE {where}", (value,))
        if not rows:
            return None
        row = rows[0]
        invoices = self._rows("SELECT * FROM invoices WHERE customer_id = %s ORDER BY date DESC, invoice_id",
                              (row["customer_id"],))
        contract = {"status": row["contract_status"], **{k: row[k] for k in _CONTRACT}}
        return Customer.model_validate({**row, "contract": contract, "invoices": invoices})

    def get(self, customer_id: str) -> Customer | None:
        return self._customer("customer_id = %s", customer_id)

    def find_by_email(self, email: str) -> Customer | None:
        return self._customer("lower(email) = %s", email.strip().lower())

    def mark_refunded(self, customer_id: str, invoice_id: str) -> None:
        self._write("UPDATE invoices SET refunded = true WHERE customer_id = %s AND invoice_id = %s",
                    (customer_id, invoice_id))

    def set_tier(self, customer_id: str, tier: str) -> None:
        self._write("UPDATE customers SET tier = %s WHERE customer_id = %s", (tier, customer_id))

    def set_cancel_at_period_end(self, customer_id: str) -> None:
        self._write("UPDATE customers SET cancel_at_period_end = true WHERE customer_id = %s", (customer_id,))

    @staticmethod
    def _ticket(row: dict) -> Ticket:
        return Ticket(ticket_id=f"TCK-{row['id']:04d}", customer_id=row["customer_id"], reason=row["reason"],
                      summary=row["summary"], priority=row["priority"], created_at=row["created_at"].timestamp())

    @property
    def tickets(self) -> list[Ticket]:
        return [self._ticket(row) for row in self._rows("SELECT * FROM tickets ORDER BY id")]

    def add_ticket(self, customer_id: str | None, reason: str, summary: str,
                   priority: str = "normal") -> Ticket:
        return self._ticket(self._rows(
            "INSERT INTO tickets (customer_id, reason, summary, priority) VALUES (%s, %s, %s, %s) RETURNING *",
            (customer_id, reason, summary, priority))[0])

    def add_ticket_note(self, ticket_id: str, note: str) -> bool:
        return bool(self._rows(
            "UPDATE tickets SET summary = left(summary || ' ' || %s, %s) WHERE id = %s RETURNING id",
            (note, MAX_TICKET_CHARS, int(ticket_id.removeprefix("TCK-")))))

    def list_personas(self) -> list[dict]:
        """The demo sign-in picker: featured customers only."""
        return self._rows("SELECT customer_id, name, email, tier, card_last4 FROM customers "
                          "WHERE featured ORDER BY customer_id")

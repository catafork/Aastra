"""Customers Space service: customer summaries, Udharo balances, and individual ledgers."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

from fastapi import HTTPException

from aastra.db import db_session
from aastra.formatting import format_npr_spoken, sanitize_tts
from aastra.schemas import (
    CustomerDetailResponse,
    CustomerLedgerEntryResponse,
    CustomersSpaceResponse,
    CustomersSpaceSummary,
    CustomerSummaryResponse,
    HudState,
    LedgerEntryType,
    LineItem,
)


def row_to_customer_summary(row: sqlite3.Row) -> CustomerSummaryResponse:
    """Convert a SQLite customer row into a CustomerSummaryResponse."""
    udharo = round(float(row["udharo_balance"]), 2)
    return CustomerSummaryResponse(
        id=int(row["id"]),
        name=str(row["name"]),
        phone=str(row["phone"]),
        address=str(row["address"]),
        udharo_balance=udharo,
        total_purchases=round(float(row["total_purchases"]), 2),
        total_paid=round(float(row["total_paid"]), 2),
        has_udharo=udharo > 0,
        notes=str(row["notes"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def get_customers_space(db_path: Path) -> CustomersSpaceResponse:
    """Return all Customer Spaces and factory-wide Udharo receivable totals."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                id, name, phone, address, udharo_balance,
                total_purchases, total_paid, notes, created_at, updated_at
            FROM customers
            ORDER BY udharo_balance DESC, name ASC
            """
        ).fetchall()

    customers = [row_to_customer_summary(row) for row in rows]
    total_customers = len(customers)
    customers_with_udharo = sum(1 for c in customers if c.has_udharo)
    total_udharo = round(sum(c.udharo_balance for c in customers), 2)
    total_purchases = round(sum(c.total_purchases for c in customers), 2)
    total_paid = round(sum(c.total_paid for c in customers), 2)

    hud_state: HudState = "alert" if total_udharo > 0 else "idle"
    if total_udharo > 0:
        tts_text = (
            f"You have {total_customers} customers. {customers_with_udharo} "
            f"have unpaid Udharo totaling {format_npr_spoken(total_udharo)}."
        )
    else:
        tts_text = (
            f"You have {total_customers} customers and no unpaid Udharo balances right now."
        )

    return CustomersSpaceResponse(
        summary=CustomersSpaceSummary(
            total_customers=total_customers,
            customers_with_udharo=customers_with_udharo,
            total_udharo_receivable_npr=total_udharo,
            total_purchases_npr=total_purchases,
            total_paid_npr=total_paid,
        ),
        customers=customers,
        hud_state=hud_state,
        tts_text=tts_text,
    )


def _parse_line_items(items_json: str) -> list[LineItem]:
    """Parse stored JSON line items into typed LineItem models."""
    try:
        raw_items = json.loads(items_json)
    except json.JSONDecodeError:
        return []
    if not isinstance(raw_items, list):
        return []
    parsed: list[LineItem] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        try:
            quantity = float(entry.get("quantity", 0.0))
            unit_price = float(entry.get("unit_price", 0.0))
            total = float(entry.get("total", 0.0))
        except (TypeError, ValueError):
            continue
        parsed.append(
            LineItem(
                name=str(entry.get("name", "")),
                quantity=quantity,
                unit_price=unit_price,
                total=total,
            )
        )
    return parsed


def get_customer_detail(db_path: Path, customer_id: int) -> CustomerDetailResponse:
    """Return a single Customer Space with full purchase and payment history."""
    with db_session(db_path) as conn:
        customer_row = conn.execute(
            """
            SELECT
                id, name, phone, address, udharo_balance,
                total_purchases, total_paid, notes, created_at, updated_at
            FROM customers
            WHERE id = ?
            """,
            (customer_id,),
        ).fetchone()
        if customer_row is None:
            raise HTTPException(
                status_code=404,
                detail=f"Customer with ID {customer_id} was not found.",
            )

        ledger_rows = conn.execute(
            """
            SELECT
                id, customer_id, transaction_id, entry_type, items_json,
                total_amount, paid_amount, udharo_delta, balance_after,
                notes, created_at
            FROM customer_ledger
            WHERE customer_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (customer_id,),
        ).fetchall()

    customer = row_to_customer_summary(customer_row)
    ledger = [
        CustomerLedgerEntryResponse(
            id=int(row["id"]),
            customer_id=int(row["customer_id"]),
            transaction_id=int(row["transaction_id"]) if row["transaction_id"] is not None else None,
            entry_type=cast(LedgerEntryType, str(row["entry_type"])),
            items=_parse_line_items(str(row["items_json"])),
            total_amount=round(float(row["total_amount"]), 2),
            paid_amount=round(float(row["paid_amount"]), 2),
            udharo_delta=round(float(row["udharo_delta"]), 2),
            balance_after=round(float(row["balance_after"]), 2),
            notes=str(row["notes"]),
            created_at=str(row["created_at"]),
        )
        for row in ledger_rows
    ]

    purchase_history = [entry for entry in ledger if entry.entry_type != "payment"]
    payment_history = [entry for entry in ledger if entry.entry_type == "payment"]

    hud_state: HudState = "alert" if customer.has_udharo else "idle"
    if customer.has_udharo:
        tts_text = (
            f"{customer.name} currently owes {format_npr_spoken(customer.udharo_balance)} "
            f"in Udharo across {len(purchase_history)} purchase"
            f"{'s' if len(purchase_history) != 1 else ''} and {len(payment_history)} payment"
            f"{'s' if len(payment_history) != 1 else ''}."
        )
    else:
        tts_text = (
            f"{customer.name} has no unpaid Udharo. Total purchases are "
            f"{format_npr_spoken(customer.total_purchases)}."
        )

    return CustomerDetailResponse(
        customer=customer,
        purchase_history=purchase_history,
        payment_history=payment_history,
        ledger=ledger,
        hud_state=hud_state,
        tts_text=sanitize_tts(tts_text),
    )

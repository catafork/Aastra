"""Customers Space service: customer summaries, Udharo balances, individual ledgers, and CRUD."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from fastapi import HTTPException

from aastra.db import db_session
from aastra.formatting import business_date, format_npr_spoken, sanitize_tts
from aastra.schemas import (
    CustomerCreateRequest,
    CustomerDetailResponse,
    CustomerLedgerEntryResponse,
    CustomerPaymentRequest,
    CustomersSpaceResponse,
    CustomersSpaceSummary,
    CustomerSummaryResponse,
    CustomerUpdateRequest,
    HudState,
    LedgerEntryType,
    LineItem,
)
from aastra.services.alerts import sync_operational_alerts


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def create_or_update_customer(
    db_path: Path, req: CustomerCreateRequest
) -> CustomerSummaryResponse:
    """Create a new Customer Space or update an existing one by case-insensitive name."""
    now_iso = _utc_now_iso()
    name = " ".join(req.name.split())
    phone = req.phone.strip()
    email = req.email.strip()
    address = req.address.strip()
    notes = req.notes.strip()
    party_type = req.party_type
    is_favorite_int = 1 if req.is_favorite else 0

    with db_session(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM customers WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))",
            (name,),
        ).fetchone()
        if existing is not None:
            next_party_type = (
                party_type if "party_type" in req.model_fields_set else str(existing["party_type"])
            )
            next_is_favorite = (
                is_favorite_int
                if "is_favorite" in req.model_fields_set
                else int(existing["is_favorite"])
            )
            conn.execute(
                """
                UPDATE customers
                SET phone = CASE WHEN ? != '' THEN ? ELSE phone END,
                    email = CASE WHEN ? != '' THEN ? ELSE email END,
                    address = CASE WHEN ? != '' THEN ? ELSE address END,
                    notes = CASE WHEN ? != '' THEN ? ELSE notes END,
                    party_type = ?,
                    is_favorite = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    phone,
                    phone,
                    email,
                    email,
                    address,
                    address,
                    notes,
                    notes,
                    next_party_type,
                    next_is_favorite,
                    now_iso,
                    int(existing["id"]),
                ),
            )
            row = conn.execute(
                "SELECT * FROM customers WHERE id = ?", (int(existing["id"]),)
            ).fetchone()
            assert row is not None
            return row_to_customer_summary(row)

        cursor = conn.execute(
            """
            INSERT INTO customers (
                name, phone, email, address, udharo_balance, total_purchases,
                total_paid, notes, party_type, is_favorite, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 0.0, 0.0, 0.0, ?, ?, ?, ?, ?)
            """,
            (name, phone, email, address, notes, party_type, is_favorite_int, now_iso, now_iso),
        )
        assert cursor.lastrowid is not None
        row = conn.execute(
            "SELECT * FROM customers WHERE id = ?", (int(cursor.lastrowid),)
        ).fetchone()
        assert row is not None
        return row_to_customer_summary(row)


def update_customer(
    db_path: Path, customer_id: int, req: CustomerUpdateRequest
) -> CustomerSummaryResponse:
    """Update metadata for an existing Customer Space."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM customers WHERE id = ?", (customer_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(
                status_code=404, detail=f"Customer {customer_id} was not found."
            )
        old_name = str(existing["name"])
        name = (
            " ".join(req.name.split())
            if req.name and req.name.strip()
            else old_name
        )
        if name.lower() != old_name.lower():
            duplicate = conn.execute(
                "SELECT id FROM customers WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) AND id != ?",
                (name, customer_id),
            ).fetchone()
            if duplicate is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"A party named '{name}' already exists.",
                )
        phone = req.phone.strip() if req.phone is not None else str(existing["phone"])
        email = req.email.strip() if req.email is not None else str(existing["email"])
        address = req.address.strip() if req.address is not None else str(existing["address"])
        notes = req.notes.strip() if req.notes is not None else str(existing["notes"])
        party_type = (
            req.party_type
            if req.party_type is not None
            else str(existing["party_type"])
        )
        is_favorite_int = (
            (1 if req.is_favorite else 0)
            if req.is_favorite is not None
            else int(existing["is_favorite"])
        )
        conn.execute(
            """
            UPDATE customers
            SET name = ?, phone = ?, email = ?, address = ?, notes = ?,
                party_type = ?, is_favorite = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                name,
                phone,
                email,
                address,
                notes,
                party_type,
                is_favorite_int,
                now_iso,
                customer_id,
            ),
        )
        if name != old_name:
            conn.execute(
                """
                UPDATE transactions
                SET vendor_or_customer = ?
                WHERE customer_id = ? OR LOWER(TRIM(vendor_or_customer)) = LOWER(TRIM(?))
                """,
                (name, customer_id, old_name),
            )
            conn.execute(
                """
                UPDATE alerts
                SET message = REPLACE(message, ?, ?)
                WHERE alert_type = 'udharo_overdue' AND is_resolved = 0
                """,
                (f"Unpaid Udharo balance: {old_name} owes ", f"Unpaid Udharo balance: {name} owes "),
            )
        row = conn.execute(
            "SELECT * FROM customers WHERE id = ?", (customer_id,)
        ).fetchone()
        assert row is not None
        return row_to_customer_summary(row)


def delete_customer(db_path: Path, customer_id: int) -> None:
    """Delete a Customer Space cleanly and refresh alerts."""
    with db_session(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM customers WHERE id = ?", (customer_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(
                status_code=404, detail=f"Customer {customer_id} was not found."
            )
        if conn.execute("SELECT 1 FROM transactions WHERE customer_id=?", (customer_id,)).fetchone():
            raise HTTPException(status_code=409, detail="Keep this customer to preserve transaction history.")
        conn.execute(
            "DELETE FROM customer_ledger WHERE customer_id = ?",
            (customer_id,),
        )
        conn.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
        sync_operational_alerts(conn)


def row_to_customer_summary(
    row: sqlite3.Row, *, order_count: int = 0
) -> CustomerSummaryResponse:
    """Convert a SQLite customer row into a CustomerSummaryResponse."""
    udharo = round(float(row["udharo_balance"]), 2)
    keys = row.keys()
    return CustomerSummaryResponse(
        id=int(row["id"]),
        name=str(row["name"]),
        phone=str(row["phone"]),
        email=str(row["email"]) if "email" in keys and row["email"] is not None else "",
        address=str(row["address"]),
        udharo_balance=udharo,
        total_purchases=round(float(row["total_purchases"]), 2),
        total_paid=round(float(row["total_paid"]), 2),
        order_count=order_count,
        has_udharo=udharo > 0,
        notes=str(row["notes"]),
        party_type="retailer" if row["party_type"] == "retailer" else "customer",
        is_favorite=bool(row["is_favorite"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def get_customers_space(db_path: Path) -> CustomersSpaceResponse:
    """Return all Customer Spaces and factory-wide receivable totals."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                id, name, phone, email, address, udharo_balance,
                total_purchases, total_paid, notes, party_type, is_favorite,
                created_at, updated_at
            FROM customers
            ORDER BY udharo_balance DESC, name ASC
            """
        ).fetchall()
        order_counts = {
            int(r["customer_id"]): int(r["cnt"])
            for r in conn.execute(
                """
                SELECT customer_id, COUNT(*) AS cnt
                FROM customer_ledger
                WHERE entry_type != 'payment'
                GROUP BY customer_id
                """
            ).fetchall()
        }

    customers = [
        row_to_customer_summary(row, order_count=order_counts.get(int(row["id"]), 0))
        for row in rows
    ]
    total_customers = len(customers)
    customers_with_udharo = sum(1 for c in customers if c.has_udharo)
    total_udharo = round(sum(c.udharo_balance for c in customers), 2)
    total_purchases = round(sum(c.total_purchases for c in customers), 2)
    total_paid = round(sum(c.total_paid for c in customers), 2)

    hud_state: HudState = "alert" if total_udharo > 0 else "idle"
    if total_udharo > 0:
        tts_text = (
            f"You have {total_customers} parties. {customers_with_udharo} "
            f"have an unpaid balance due totaling {format_npr_spoken(total_udharo)}."
        )
    else:
        tts_text = (
            f"You have {total_customers} parties and no unpaid balance due right now."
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
                unit=str(entry.get("unit", "")),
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
                id, name, phone, email, address, udharo_balance,
                total_purchases, total_paid, notes, party_type, is_favorite,
                created_at, updated_at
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
    customer = row_to_customer_summary(customer_row, order_count=len(purchase_history))

    hud_state: HudState = "alert" if customer.has_udharo else "idle"
    if customer.has_udharo:
        tts_text = (
            f"{customer.name} currently has an outstanding balance due of "
            f"{format_npr_spoken(customer.udharo_balance)} across {len(purchase_history)} order"
            f"{'s' if len(purchase_history) != 1 else ''} and {len(payment_history)} payment"
            f"{'s' if len(payment_history) != 1 else ''}."
        )
    else:
        tts_text = (
            f"{customer.name} has no unpaid balance due. Total purchases are "
            f"{format_npr_spoken(customer.total_purchases)}."
        )

    return CustomerDetailResponse(
        customer=customer,
        total_bought=customer.total_purchases,
        total_paid=customer.total_paid,
        balance_due=customer.udharo_balance,
        order_count=len(purchase_history),
        purchase_history=purchase_history,
        payment_history=payment_history,
        ledger=ledger,
        hud_state=hud_state,
        tts_text=sanitize_tts(tts_text),
    )


def apply_customer_payment_in_tx(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    amount: float,
    notes: str,
    now_iso: str,
) -> tuple[str, float]:
    """Validate and apply a customer balance payment inside an open SQLite transaction.

    Returns ``(customer_name, new_balance)``.
    """
    rounded_amount = round(float(amount), 2)
    if rounded_amount <= 0:
        raise HTTPException(status_code=409, detail="Payment amount must be greater than zero.")

    customer_row = conn.execute(
        "SELECT * FROM customers WHERE id = ?",
        (customer_id,),
    ).fetchone()
    if customer_row is None:
        raise HTTPException(
            status_code=404, detail=f"Customer {customer_id} was not found."
        )

    customer_name = str(customer_row["name"])
    current_balance = round(float(customer_row["udharo_balance"]), 2)
    if current_balance <= 0:
        raise HTTPException(
            status_code=409,
            detail=f"{customer_name} currently has no unpaid balance due to settle.",
        )
    if rounded_amount > current_balance:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Payment of {format_npr_spoken(rounded_amount)} exceeds {customer_name}'s balance "
                f"due of {format_npr_spoken(current_balance)}."
            ),
        )

    new_balance = round(current_balance - rounded_amount, 2)
    new_total_paid = round(float(customer_row["total_paid"]) + rounded_amount, 2)
    conn.execute(
        """
        UPDATE customers
        SET udharo_balance = ?, total_paid = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_balance, new_total_paid, now_iso, customer_id),
    )

    clean_notes = notes.strip()
    tx_cursor = conn.execute(
        """
        INSERT INTO transactions (
            type, vendor_or_customer, customer_id, payment_status,
            paid_amount, udharo_amount, items_json, subtotal, tax,
            total_amount, bill_number, bill_date, bill_image_path,
            audit_status, audit_notes, created_at
        ) VALUES (
            'customer_payment', ?, ?, 'paid', ?, 0.0, '[]', ?, 0.0, ?,
            NULL, ?, NULL, 'verified', ?, ?
        )
        """,
        (
            customer_name,
            customer_id,
            rounded_amount,
            rounded_amount,
            rounded_amount,
            business_date(),
            clean_notes or "Customer balance payment recorded.",
            now_iso,
        ),
    )
    assert tx_cursor.lastrowid is not None

    conn.execute(
        """
        INSERT INTO customer_ledger (
            customer_id, transaction_id, entry_type, items_json,
            total_amount, paid_amount, udharo_delta, balance_after,
            notes, created_at
        ) VALUES (?, ?, 'payment', '[]', ?, ?, ?, ?, ?, ?)
        """,
        (
            customer_id,
            int(tx_cursor.lastrowid),
            rounded_amount,
            rounded_amount,
            round(-rounded_amount, 2),
            new_balance,
            clean_notes or f"Payment of {format_npr_spoken(rounded_amount)}.",
            now_iso,
        ),
    )
    return customer_name, new_balance


def record_customer_payment(
    db_path: Path, customer_id: int, req: CustomerPaymentRequest
) -> CustomerDetailResponse:
    """Record a direct payment inside a Customer Space atomically and return fresh detail."""
    now_iso = _utc_now_iso()
    amount = round(float(req.amount), 2)

    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        customer_name, new_balance = apply_customer_payment_in_tx(
            conn,
            customer_id=customer_id,
            amount=amount,
            notes=req.notes,
            now_iso=now_iso,
        )
        sync_operational_alerts(conn)

    detail = get_customer_detail(db_path, customer_id)
    spoken = (
        f"Recorded a payment of {format_npr_spoken(amount)} from {customer_name}. "
        f"Their remaining balance due is now {format_npr_spoken(new_balance)}."
    )
    return detail.model_copy(update={"hud_state": "success", "tts_text": sanitize_tts(spoken)})

"""1-Click Confirmation Gate: stage, atomically confirm, or cancel Pending Actions."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import HTTPException
from pydantic import ValidationError

from aastra.db import db_session
from aastra.formatting import format_npr_spoken, format_qty, sanitize_tts
from aastra.schemas import (
    ActionResolutionResponse,
    DashboardStateSnapshot,
    LedgerEntryType,
    MessageChannel,
    PaymentStatus,
    PendingActionResponse,
    PendingActionStatus,
    PendingActionType,
    StockSheetNewItemPreview,
    StockSheetUpdatePreview,
)
from aastra.services.alerts import get_active_alerts, sync_operational_alerts
from aastra.services.customers import get_customers_space
from aastra.services.inventory import get_inventory_space
from aastra.services.messages import send_message_in_tx


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _row_to_pending_action(row: sqlite3.Row) -> PendingActionResponse:
    try:
        diff_preview = json.loads(str(row["diff_preview_json"]))
        if not isinstance(diff_preview, dict):
            diff_preview = {}
    except json.JSONDecodeError:
        diff_preview = {}

    return PendingActionResponse(
        id=int(row["id"]),
        action_type=cast(PendingActionType, str(row["action_type"])),
        summary_text=str(row["summary_text"]),
        diff_preview=diff_preview,
        status=cast(PendingActionStatus, str(row["status"])),
        created_at=str(row["created_at"]),
        resolved_at=str(row["resolved_at"]) if row["resolved_at"] is not None else None,
    )


def stage_pending_action(
    db_path: Path,
    *,
    action_type: PendingActionType,
    summary_text: str,
    payload: dict[str, Any],
    diff_preview: dict[str, Any],
) -> PendingActionResponse:
    """Persist a single Pending Action awaiting 1-click user confirmation."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO pending_actions (
                action_type, summary_text, payload_json, diff_preview_json,
                status, created_at, resolved_at
            ) VALUES (?, ?, ?, ?, 'pending', ?, NULL)
            """,
            (
                action_type,
                summary_text,
                json.dumps(payload),
                json.dumps(diff_preview),
                now_iso,
            ),
        )
        assert cursor.lastrowid is not None
        row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (int(cursor.lastrowid),),
        ).fetchone()
        assert row is not None
        return _row_to_pending_action(row)


def _find_or_create_customer(
    conn: sqlite3.Connection, customer_name: str, now_iso: str
) -> sqlite3.Row:
    existing = conn.execute(
        "SELECT * FROM customers WHERE LOWER(name) = LOWER(?)",
        (customer_name.strip(),),
    ).fetchone()
    if existing is not None:
        return cast(sqlite3.Row, existing)

    cursor = conn.execute(
        """
        INSERT INTO customers (
            name, phone, address, udharo_balance, total_purchases,
            total_paid, notes, created_at, updated_at
        ) VALUES (?, '', '', 0.0, 0.0, 0.0, 'Created from AASTRA sale entry.', ?, ?)
        """,
        (customer_name.strip(), now_iso, now_iso),
    )
    assert cursor.lastrowid is not None
    created = conn.execute(
        "SELECT * FROM customers WHERE id = ?",
        (int(cursor.lastrowid),),
    ).fetchone()
    assert created is not None
    return cast(sqlite3.Row, created)


def _execute_log_sale(
    conn: sqlite3.Connection, payload: dict[str, Any], now_iso: str
) -> str:
    customer_name = str(payload["customer_name"]).strip()
    item_id = int(payload["inventory_id"])
    quantity = float(payload["quantity"])
    payment_status = cast(PaymentStatus, str(payload["payment_status"]))

    if quantity <= 0:
        raise HTTPException(status_code=409, detail="Sale quantity must be greater than zero.")

    inv_row = conn.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
    if inv_row is None:
        raise HTTPException(status_code=404, detail="Inventory item no longer exists.")

    current_qty = float(inv_row["quantity"])
    item_name = str(inv_row["name"])
    unit = str(inv_row["unit"])
    unit_price = float(payload.get("unit_price", inv_row["selling_price"]))

    # Negative-stock guard: block confirming if stock dropped since staging.
    if current_qty < quantity:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Insufficient stock for {item_name}: only {format_qty(current_qty)} {unit} "
                f"available, cannot sell {format_qty(quantity)} {unit}."
            ),
        )

    new_qty = round(current_qty - quantity, 2)
    total_amount = round(quantity * unit_price, 2)

    if payment_status == "paid":
        paid_amount = total_amount
        udharo_amount = 0.0
        ledger_entry_type: LedgerEntryType = "sale_paid"
    elif payment_status == "udharo":
        paid_amount = 0.0
        udharo_amount = total_amount
        ledger_entry_type = "sale_udharo"
    else:
        paid_amount = round(float(payload.get("paid_amount", 0.0)), 2)
        paid_amount = max(0.0, min(total_amount, paid_amount))
        udharo_amount = round(total_amount - paid_amount, 2)
        ledger_entry_type = "sale_partial"

    conn.execute(
        "UPDATE inventory SET quantity = ?, updated_at = ? WHERE id = ?",
        (new_qty, now_iso, item_id),
    )

    customer_row = _find_or_create_customer(conn, customer_name, now_iso)
    customer_id = int(customer_row["id"])
    resolved_customer_name = str(customer_row["name"])
    new_udharo_balance = round(float(customer_row["udharo_balance"]) + udharo_amount, 2)
    new_total_purchases = round(float(customer_row["total_purchases"]) + total_amount, 2)
    new_total_paid = round(float(customer_row["total_paid"]) + paid_amount, 2)

    conn.execute(
        """
        UPDATE customers
        SET udharo_balance = ?, total_purchases = ?, total_paid = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_udharo_balance, new_total_purchases, new_total_paid, now_iso, customer_id),
    )

    items_json = json.dumps(
        [
            {
                "name": item_name,
                "quantity": quantity,
                "unit_price": unit_price,
                "total": total_amount,
            }
        ]
    )
    tx_cursor = conn.execute(
        """
        INSERT INTO transactions (
            type, vendor_or_customer, customer_id, payment_status,
            paid_amount, udharo_amount, items_json, subtotal, tax,
            total_amount, bill_number, bill_date, bill_image_path,
            audit_status, audit_notes, created_at
        ) VALUES (
            'sale', ?, ?, ?, ?, ?, ?, ?, 0.0, ?, NULL, ?, NULL,
            'verified', 'Confirmed via AASTRA 1-click confirmation gate.', ?
        )
        """,
        (
            resolved_customer_name,
            customer_id,
            payment_status,
            paid_amount,
            udharo_amount,
            items_json,
            total_amount,
            total_amount,
            now_iso[:10],
            now_iso,
        ),
    )
    assert tx_cursor.lastrowid is not None

    note = str(payload.get("notes", "")).strip() or f"Sale of {format_qty(quantity)} {unit} of {item_name}."
    conn.execute(
        """
        INSERT INTO customer_ledger (
            customer_id, transaction_id, entry_type, items_json,
            total_amount, paid_amount, udharo_delta, balance_after,
            notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            customer_id,
            int(tx_cursor.lastrowid),
            ledger_entry_type,
            items_json,
            total_amount,
            paid_amount,
            udharo_amount,
            new_udharo_balance,
            note,
            now_iso,
        ),
    )

    if payment_status == "udharo":
        return (
            f"Confirmed. Recorded {format_qty(quantity)} {unit} of {item_name} for "
            f"{resolved_customer_name} on Udharo for {format_npr_spoken(total_amount)}. "
            f"{format_qty(new_qty)} {unit} remain in stock and {resolved_customer_name}'s "
            f"Udharo balance is now {format_npr_spoken(new_udharo_balance)}."
        )
    if payment_status == "partial":
        return (
            f"Confirmed. Recorded {format_qty(quantity)} {unit} of {item_name} for "
            f"{resolved_customer_name} totaling {format_npr_spoken(total_amount)}, with "
            f"{format_npr_spoken(paid_amount)} paid and {format_npr_spoken(udharo_amount)} "
            f"added to Udharo."
        )
    return (
        f"Confirmed. Recorded paid sale of {format_qty(quantity)} {unit} of {item_name} "
        f"to {resolved_customer_name} for {format_npr_spoken(total_amount)}. "
        f"{format_qty(new_qty)} {unit} remain in stock."
    )


def _execute_record_payment(
    conn: sqlite3.Connection, payload: dict[str, Any], now_iso: str
) -> str:
    customer_id = int(payload["customer_id"])
    amount = round(float(payload["amount"]), 2)
    if amount <= 0:
        raise HTTPException(status_code=409, detail="Payment amount must be greater than zero.")

    customer_row = conn.execute(
        "SELECT * FROM customers WHERE id = ?",
        (customer_id,),
    ).fetchone()
    if customer_row is None:
        raise HTTPException(status_code=404, detail="Customer was not found.")

    customer_name = str(customer_row["name"])
    current_balance = round(float(customer_row["udharo_balance"]), 2)
    if current_balance <= 0:
        raise HTTPException(
            status_code=409,
            detail=f"{customer_name} currently has no unpaid Udharo balance to settle.",
        )
    if amount > current_balance:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Payment of {format_npr_spoken(amount)} exceeds {customer_name}'s unpaid "
                f"Udharo balance of {format_npr_spoken(current_balance)}."
            ),
        )
    new_balance = round(current_balance - amount, 2)
    udharo_delta = round(-amount, 2)
    new_total_paid = round(float(customer_row["total_paid"]) + amount, 2)

    conn.execute(
        """
        UPDATE customers
        SET udharo_balance = ?, total_paid = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_balance, new_total_paid, now_iso, customer_id),
    )

    tx_cursor = conn.execute(
        """
        INSERT INTO transactions (
            type, vendor_or_customer, customer_id, payment_status,
            paid_amount, udharo_amount, items_json, subtotal, tax,
            total_amount, bill_number, bill_date, bill_image_path,
            audit_status, audit_notes, created_at
        ) VALUES (
            'customer_payment', ?, ?, 'paid', ?, 0.0, '[]', ?, 0.0, ?,
            NULL, ?, NULL, 'verified', 'Customer Udharo payment confirmed.', ?
        )
        """,
        (
            customer_name,
            customer_id,
            amount,
            amount,
            amount,
            now_iso[:10],
            now_iso,
        ),
    )
    assert tx_cursor.lastrowid is not None

    note = str(payload.get("notes", "")).strip() or f"Udharo payment of {format_npr_spoken(amount)}."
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
            amount,
            amount,
            udharo_delta,
            new_balance,
            note,
            now_iso,
        ),
    )

    return (
        f"Confirmed. Recorded a payment of {format_npr_spoken(amount)} from {customer_name}. "
        f"Their remaining Udharo balance is now {format_npr_spoken(new_balance)}."
    )


def _execute_update_stock(
    conn: sqlite3.Connection, payload: dict[str, Any], now_iso: str
) -> str:
    item_id = int(payload["inventory_id"])
    inv_row = conn.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
    if inv_row is None:
        raise HTTPException(status_code=404, detail="Inventory item was not found.")

    current_qty = float(inv_row["quantity"])
    item_name = str(inv_row["name"])
    unit = str(inv_row["unit"])

    if "delta" in payload and payload["delta"] is not None:
        new_qty = round(current_qty + float(payload["delta"]), 2)
    else:
        new_qty = round(float(payload["new_quantity"]), 2)

    if new_qty < 0:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot reduce {item_name} below zero: current stock is "
                f"{format_qty(current_qty)} {unit}."
            ),
        )

    conn.execute(
        "UPDATE inventory SET quantity = ?, updated_at = ? WHERE id = ?",
        (new_qty, now_iso, item_id),
    )
    return (
        f"Confirmed. Updated {item_name} stock from {format_qty(current_qty)} to "
        f"{format_qty(new_qty)} {unit}."
    )


def _validate_non_negative_inventory_fields(
    *,
    label: str,
    quantity: float,
    unit_cost: float,
    selling_price: float,
    reorder_threshold: float,
) -> None:
    if quantity < 0 or unit_cost < 0 or selling_price < 0 or reorder_threshold < 0:
        raise HTTPException(
            status_code=409,
            detail=f"Invalid negative quantity, price, or threshold for '{label}'.",
        )


def _execute_bulk_update_stock(
    conn: sqlite3.Connection, payload: dict[str, Any], now_iso: str
) -> str:
    raw_updates = payload.get("updates")
    raw_new_items = payload.get("new_items")
    updates_list = raw_updates if isinstance(raw_updates, list) else []
    new_items_list = raw_new_items if isinstance(raw_new_items, list) else []

    if not updates_list and not new_items_list:
        raise HTTPException(
            status_code=409,
            detail="Bulk stock update contains no valid inventory changes to apply.",
        )

    try:
        parsed_updates = [StockSheetUpdatePreview.model_validate(item) for item in updates_list]
        parsed_new_items = [
            StockSheetNewItemPreview.model_validate(item) for item in new_items_list
        ]
    except ValidationError as exc:
        raise HTTPException(
            status_code=409,
            detail="Bulk stock update payload is malformed.",
        ) from exc

    updated_count = 0
    for upd in parsed_updates:
        inv_row = conn.execute(
            "SELECT id, name FROM inventory WHERE id = ?",
            (upd.inventory_id,),
        ).fetchone()
        if inv_row is None:
            raise HTTPException(
                status_code=409,
                detail=f"Inventory item '{upd.name}' no longer exists.",
            )

        qty_after = round(upd.quantity_after, 2)
        unit_cost = round(upd.unit_cost_after, 2)
        selling_price = round(upd.selling_price_after, 2)
        reorder_threshold = round(upd.reorder_threshold, 2)
        _validate_non_negative_inventory_fields(
            label=str(inv_row["name"]),
            quantity=qty_after,
            unit_cost=unit_cost,
            selling_price=selling_price,
            reorder_threshold=reorder_threshold,
        )

        conn.execute(
            """
            UPDATE inventory
            SET category = ?,
                quantity = ?,
                unit = ?,
                reorder_threshold = ?,
                unit_cost = ?,
                selling_price = ?,
                supplier_name = ?,
                supplier_contact = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                upd.category,
                qty_after,
                upd.unit,
                reorder_threshold,
                unit_cost,
                selling_price,
                upd.supplier_name,
                upd.supplier_contact,
                now_iso,
                upd.inventory_id,
            ),
        )
        updated_count += 1

    created_count = 0
    for new_item in parsed_new_items:
        sku = new_item.sku.strip()
        name = new_item.name.strip()
        qty = round(new_item.quantity, 2)
        unit_cost = round(new_item.unit_cost, 2)
        selling_price = round(new_item.selling_price, 2)
        reorder_threshold = round(new_item.reorder_threshold, 2)
        if not sku or not name:
            raise HTTPException(
                status_code=409,
                detail="New inventory item is missing a valid SKU or name.",
            )
        _validate_non_negative_inventory_fields(
            label=name,
            quantity=qty,
            unit_cost=unit_cost,
            selling_price=selling_price,
            reorder_threshold=reorder_threshold,
        )

        existing_sku = conn.execute(
            "SELECT id FROM inventory WHERE LOWER(sku) = LOWER(?)",
            (sku,),
        ).fetchone()
        if existing_sku is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"SKU '{sku}' for new item '{name}' already exists in inventory. "
                    "Please re-upload the stock sheet."
                ),
            )

        existing_name = conn.execute(
            "SELECT id FROM inventory WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))",
            (name,),
        ).fetchone()
        if existing_name is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Inventory item '{name}' was already added since this sheet was staged. "
                    "Please re-upload the stock sheet."
                ),
            )

        conn.execute(
            """
            INSERT INTO inventory (
                sku, name, category, quantity, unit, reorder_threshold,
                unit_cost, selling_price, supplier_name, supplier_contact, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sku,
                name,
                new_item.category,
                qty,
                new_item.unit,
                reorder_threshold,
                unit_cost,
                selling_price,
                new_item.supplier_name,
                new_item.supplier_contact,
                now_iso,
            ),
        )
        created_count += 1

    parts: list[str] = ["Confirmed. Bulk stock import applied:"]
    summary_bits: list[str] = []
    if updated_count:
        summary_bits.append(
            f"updated {updated_count} existing inventory item{'s' if updated_count != 1 else ''}"
        )
    if created_count:
        summary_bits.append(
            f"added {created_count} new inventory item{'s' if created_count != 1 else ''}"
        )
    parts.append(" and ".join(summary_bits) + ".")
    parts.append("Low stock alerts have been refreshed.")
    return " ".join(parts)


def _execute_send_message(conn: sqlite3.Connection, payload: dict[str, Any]) -> str:
    channel = cast(MessageChannel, str(payload["channel"]))
    recipient_name = str(payload["recipient_name"])
    recipient_contact = str(payload.get("recipient_contact", ""))
    subject = str(payload.get("subject", ""))
    body = str(payload["body"])

    send_message_in_tx(
        conn,
        channel=channel,
        recipient_name=recipient_name,
        recipient_contact=recipient_contact,
        subject=subject,
        body=body,
    )
    return f"Confirmed. Sent your {channel} message to {recipient_name} and logged it in the outbox."


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _resolve_bill_discrepancy_alerts(conn: sqlite3.Connection, term: str) -> int:
    escaped = _escape_like(term)
    cursor = conn.execute(
        """
        UPDATE alerts
        SET is_resolved = 1
        WHERE alert_type = 'bill_discrepancy'
          AND is_resolved = 0
          AND LOWER(message) LIKE LOWER(?) ESCAPE '\\'
        """,
        (f"%{escaped}%",),
    )
    return int(cursor.rowcount)


def _execute_record_bill(
    conn: sqlite3.Connection, payload: dict[str, Any], now_iso: str
) -> str:
    vendor_name = str(payload.get("vendor_name") or "Unknown Vendor").strip()
    raw_bill_number = payload.get("bill_number")
    bill_number = str(raw_bill_number).strip() if raw_bill_number else None
    raw_bill_date = payload.get("bill_date")
    bill_date = str(raw_bill_date).strip() if raw_bill_date else now_iso[:10]

    items = payload.get("items")
    items_list = items if isinstance(items, list) else []
    items_json = json.dumps(items_list)

    subtotal = round(float(payload.get("subtotal", 0.0)), 2)
    tax = round(float(payload.get("tax", 0.0)), 2)
    total_amount = round(float(payload.get("total_amount", 0.0)), 2)
    if total_amount < 0:
        raise HTTPException(status_code=409, detail="Bill total cannot be negative.")

    bill_image_path = (
        str(payload["bill_image_path"]) if payload.get("bill_image_path") else None
    )
    had_discrepancies = bool(payload.get("had_discrepancies", False))
    audit_notes = str(payload.get("audit_notes") or "Paper bill confirmed.").strip()
    resolves_flagged_id = payload.get("resolves_flagged_transaction_id")
    audit_status = "corrected" if (had_discrepancies or resolves_flagged_id is not None) else "verified"

    updated_flagged = False
    if resolves_flagged_id is not None:
        flagged_row = conn.execute(
            "SELECT id, bill_number, bill_date FROM transactions WHERE id = ? AND audit_status = 'flagged'",
            (int(resolves_flagged_id),),
        ).fetchone()
        if flagged_row is None:
            raise HTTPException(
                status_code=409,
                detail="This flagged bill has already been resolved.",
            )
        conn.execute(
            """
            UPDATE transactions
            SET vendor_or_customer = ?,
                paid_amount = ?,
                items_json = ?,
                subtotal = ?,
                tax = ?,
                total_amount = ?,
                bill_number = COALESCE(?, bill_number),
                bill_date = COALESCE(?, bill_date),
                bill_image_path = COALESCE(?, bill_image_path),
                audit_status = 'corrected',
                audit_notes = ?
            WHERE id = ?
            """,
            (
                vendor_name,
                total_amount,
                items_json,
                subtotal,
                tax,
                total_amount,
                bill_number,
                bill_date,
                bill_image_path,
                audit_notes,
                int(flagged_row["id"]),
            ),
        )
        updated_flagged = True

    if not updated_flagged:
        conn.execute(
            """
            INSERT INTO transactions (
                type, vendor_or_customer, customer_id, payment_status,
                paid_amount, udharo_amount, items_json, subtotal, tax,
                total_amount, bill_number, bill_date, bill_image_path,
                audit_status, audit_notes, created_at
            ) VALUES (
                'purchase', ?, NULL, 'paid', ?, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                vendor_name,
                total_amount,
                items_json,
                subtotal,
                tax,
                total_amount,
                bill_number,
                bill_date,
                bill_image_path,
                audit_status,
                audit_notes,
                now_iso,
            ),
        )

    # Apply Smart Split matched stock increments (never auto-create unmatched SKUs).
    matched_updates = payload.get("matched_stock_updates")
    updated_sku_count = 0
    if isinstance(matched_updates, list):
        for upd in matched_updates:
            if not isinstance(upd, dict):
                continue
            inv_id = int(upd["inventory_id"])
            delta = round(float(upd.get("delta", 0.0)), 2)
            if delta <= 0:
                continue
            inv_row = conn.execute(
                "SELECT id, quantity FROM inventory WHERE id = ?",
                (inv_id,),
            ).fetchone()
            if inv_row is None:
                continue
            new_qty = round(float(inv_row["quantity"]) + delta, 2)
            conn.execute(
                "UPDATE inventory SET quantity = ?, updated_at = ? WHERE id = ?",
                (new_qty, now_iso, inv_id),
            )
            updated_sku_count += 1

    # Resolve related bill_discrepancy alerts.
    resolved_alerts = 0
    if bill_number:
        resolved_alerts += _resolve_bill_discrepancy_alerts(conn, bill_number)
    if updated_flagged and resolved_alerts == 0 and vendor_name:
        resolved_alerts += _resolve_bill_discrepancy_alerts(conn, vendor_name)

    parts = [
        f"Confirmed. Saved {audit_status} bill from {vendor_name} for {format_npr_spoken(total_amount)}"
    ]
    if updated_sku_count > 0:
        parts.append(
            f"and updated stock for {updated_sku_count} inventory "
            f"item{'s' if updated_sku_count != 1 else ''}"
        )
    if resolved_alerts > 0:
        parts.append(
            f"while resolving {resolved_alerts} bill discrepancy "
            f"alert{'s' if resolved_alerts != 1 else ''}"
        )
    return " ".join(parts) + "."


def confirm_pending_action(db_path: Path, action_id: int) -> ActionResolutionResponse:
    """Execute a staged Pending Action atomically in 1 click and return fresh state."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail=f"Pending action {action_id} was not found.",
            )

        status = str(row["status"])
        if status != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"Pending action {action_id} has already been {status}.",
            )

        action_type = cast(PendingActionType, str(row["action_type"]))
        payload = json.loads(str(row["payload_json"]))
        if not isinstance(payload, dict):
            raise HTTPException(status_code=409, detail="Pending action payload is invalid.")

        if action_type == "log_sale":
            spoken = _execute_log_sale(conn, payload, now_iso)
        elif action_type == "record_payment":
            spoken = _execute_record_payment(conn, payload, now_iso)
        elif action_type == "update_stock":
            spoken = _execute_update_stock(conn, payload, now_iso)
        elif action_type == "bulk_update_stock":
            spoken = _execute_bulk_update_stock(conn, payload, now_iso)
        elif action_type == "send_message":
            spoken = _execute_send_message(conn, payload)
        elif action_type == "record_bill":
            spoken = _execute_record_bill(conn, payload, now_iso)
        else:
            raise HTTPException(
                status_code=409,
                detail=f"Action type '{action_type}' is not supported yet.",
            )

        conn.execute(
            "UPDATE pending_actions SET status = 'confirmed', resolved_at = ? WHERE id = ?",
            (now_iso, action_id),
        )
        sync_operational_alerts(conn)

        updated_row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        assert updated_row is not None
        action_model = _row_to_pending_action(updated_row)

    # Read fresh dashboard state right after atomic commit.
    inv_space = get_inventory_space(db_path)
    cust_space = get_customers_space(db_path)
    alerts_resp = get_active_alerts(db_path)

    return ActionResolutionResponse(
        status="confirmed",
        action=action_model,
        dashboard_state=DashboardStateSnapshot(
            inventory_summary=inv_space.summary,
            customers_summary=cust_space.summary,
            alerts_summary=alerts_resp.summary,
            active_alerts=alerts_resp.alerts,
        ),
        hud_state="success",
        tts_text=sanitize_tts(spoken),
    )


def cancel_pending_action(db_path: Path, action_id: int) -> ActionResolutionResponse:
    """Cancel a Pending Action cleanly with zero changes to business tables."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail=f"Pending action {action_id} was not found.",
            )

        status = str(row["status"])
        if status != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"Pending action {action_id} has already been {status}.",
            )

        conn.execute(
            "UPDATE pending_actions SET status = 'cancelled', resolved_at = ? WHERE id = ?",
            (now_iso, action_id),
        )
        updated_row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        assert updated_row is not None
        action_model = _row_to_pending_action(updated_row)

    return ActionResolutionResponse(
        status="cancelled",
        action=action_model,
        dashboard_state=None,
        hud_state="idle",
        tts_text="Action cancelled. No changes were made to your factory records.",
    )

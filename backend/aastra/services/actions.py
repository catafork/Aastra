"""1-Click Confirmation Gate: stage, atomically confirm, or cancel Pending Actions."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import HTTPException

from aastra.db import db_session
from aastra.formatting import business_date, format_npr_spoken, format_qty, line_total, sanitize_tts
from aastra.schemas import (
    ActionResolutionResponse,
    DashboardStateSnapshot,
    LedgerEntryType,
    MessageChannel,
    PaymentStatus,
    PendingActionResponse,
    PendingActionStatus,
    PendingActionType,
)
from aastra.services.alerts import get_active_alerts, sync_operational_alerts
from aastra.services.customers import apply_customer_payment_in_tx, get_customers_space
from aastra.services.inventory import get_inventory_space, insert_inventory_item_in_tx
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
) -> tuple[str, dict[str, Any]]:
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
    unit_cost = round(float(inv_row["unit_cost"]), 2)
    unit_price = float(payload.get("unit_price", inv_row["selling_price"]))

    if payload.get("unit", unit) != unit or payload.get("item_name", item_name) != item_name:
        raise HTTPException(status_code=409, detail="Item changed. Check Stock and repeat the sale.")
    if unit_price <= 0 or unit_price != inv_row["selling_price"]:
        raise HTTPException(status_code=409, detail="Selling price changed or missing. Review Stock and repeat the sale.")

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
    total_amount = line_total(quantity, unit_price)
    cogs = line_total(quantity, unit_cost)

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

    existed_before = (
        conn.execute(
            "SELECT id FROM customers WHERE LOWER(name) = LOWER(?)",
            (customer_name,),
        ).fetchone()
        is not None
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
                "stock_delta": -quantity,
                "inventory_id": item_id,
                "unit": unit,
                "name": item_name,
                "quantity": quantity,
                "unit_price": unit_price,
                "unit_cost": unit_cost,
                "total": total_amount,
            }
        ]
    )
    tx_cursor = conn.execute(
        """
        INSERT INTO transactions (
            type, vendor_or_customer, customer_id, payment_status,
            paid_amount, udharo_amount, items_json, subtotal, tax,
            total_amount, cost_of_goods_sold, bill_number, bill_date, bill_image_path,
            audit_status, audit_notes, created_at
        ) VALUES (
            'sale', ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, NULL, ?, NULL,
            'verified', 'Confirmed via AASTRA Smart Hybrid.', ?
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
            cogs,
            business_date(),
            now_iso,
        ),
    )
    assert tx_cursor.lastrowid is not None
    tx_id = int(tx_cursor.lastrowid)

    note = str(payload.get("notes", "")).strip() or f"Sale of {format_qty(quantity)} {unit} of {item_name}."
    ledger_cursor = conn.execute(
        """
        INSERT INTO customer_ledger (
            customer_id, transaction_id, entry_type, items_json,
            total_amount, paid_amount, udharo_delta, balance_after,
            notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            customer_id,
            tx_id,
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
    ledger_id = int(ledger_cursor.lastrowid) if ledger_cursor.lastrowid is not None else None
    undo_meta = {
        "kind": "log_sale",
        "transaction_id": tx_id,
        "ledger_id": ledger_id,
        "inventory_id": item_id,
        "stock_delta": -quantity,
        "customer_id": customer_id,
        "customer_created": not existed_before,
        "total_amount": total_amount,
        "paid_amount": paid_amount,
        "udharo_amount": udharo_amount,
        "item_name": item_name,
    }

    if payment_status == "udharo":
        spoken = (
            f"Confirmed. Recorded {format_qty(quantity)} {unit} of {item_name} for "
            f"{resolved_customer_name} on credit for {format_npr_spoken(total_amount)}. "
            f"{format_qty(new_qty)} {unit} remain in stock and {resolved_customer_name}'s "
            f"balance due is now {format_npr_spoken(new_udharo_balance)}."
        )
    elif payment_status == "partial":
        spoken = (
            f"Confirmed. Recorded {format_qty(quantity)} {unit} of {item_name} for "
            f"{resolved_customer_name} totaling {format_npr_spoken(total_amount)}, with "
            f"{format_npr_spoken(paid_amount)} paid and {format_npr_spoken(udharo_amount)} "
            f"recorded as balance due."
        )
    else:
        spoken = (
            f"Confirmed. Recorded paid cash sale of {format_qty(quantity)} {unit} of {item_name} "
            f"to {resolved_customer_name} for {format_npr_spoken(total_amount)}. "
            f"{format_qty(new_qty)} {unit} remain in stock."
        )
    return spoken, undo_meta


def _execute_record_payment(
    conn: sqlite3.Connection, payload: dict[str, Any], now_iso: str
) -> tuple[str, dict[str, Any]]:
    customer_id = int(payload["customer_id"])
    amount = round(float(payload["amount"]), 2)
    customer_name, new_balance = apply_customer_payment_in_tx(
        conn,
        customer_id=customer_id,
        amount=amount,
        notes=str(payload.get("notes", "")),
        now_iso=now_iso,
    )
    tx_row = conn.execute(
        """
        SELECT id FROM transactions
        WHERE type = 'customer_payment' AND customer_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (customer_id,),
    ).fetchone()
    ledger_row = conn.execute(
        """
        SELECT id FROM customer_ledger
        WHERE entry_type = 'payment' AND customer_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (customer_id,),
    ).fetchone()
    undo_meta = {
        "kind": "record_payment",
        "customer_id": customer_id,
        "customer_name": customer_name,
        "amount": amount,
        "transaction_id": int(tx_row["id"]) if tx_row else None,
        "ledger_id": int(ledger_row["id"]) if ledger_row else None,
    }
    return (
        f"Confirmed. Recorded a payment of {format_npr_spoken(amount)} from {customer_name}. "
        f"Their remaining balance due is now {format_npr_spoken(new_balance)}.",
        undo_meta,
    )


def _execute_update_stock(
    conn: sqlite3.Connection, payload: dict[str, Any], now_iso: str
) -> tuple[str, dict[str, Any]]:
    if payload.get("create_new"):
        sku = str(payload.get("sku") or "").strip()
        name = " ".join(str(payload.get("name") or "").split())
        category = str(payload.get("category") or "General").strip() or "General"
        unit = str(payload.get("unit") or "units").strip() or "units"
        qty = round(float(payload.get("quantity", 0.0)), 2)
        unit_cost = round(float(payload.get("unit_cost", 0.0)), 2)
        selling_price = round(float(payload.get("selling_price", 0.0)), 2)
        reorder_threshold = round(float(payload.get("reorder_threshold", 5.0)), 2)
        supplier_name = str(payload.get("supplier_name") or "Local Supplier").strip() or "Local Supplier"
        supplier_contact = str(payload.get("supplier_contact") or "").strip()

        if not name:
            raise HTTPException(
                status_code=409,
                detail="New inventory item is missing a valid name.",
            )
        _validate_non_negative_inventory_fields(
            label=name,
            quantity=qty,
            unit_cost=unit_cost,
            selling_price=selling_price,
            reorder_threshold=reorder_threshold,
        )
        new_row = insert_inventory_item_in_tx(
            conn,
            name=name,
            raw_sku=sku,
            category=category,
            quantity=qty,
            unit=unit,
            reorder_threshold=reorder_threshold,
            unit_cost=unit_cost,
            selling_price=selling_price,
            supplier_name=supplier_name,
            supplier_contact=supplier_contact,
            now_iso=now_iso,
        )
        new_item_id = int(new_row["id"])
        return (
            f"Confirmed. Added new inventory item {name} with {format_qty(qty)} {unit} to stock.",
            {"kind": "update_stock", "create_new": True, "inventory_id": new_item_id, "item_name": name},
        )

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
    delta = round(new_qty - current_qty, 2)
    return (
        f"Confirmed. Updated {item_name} stock from {format_qty(current_qty)} to "
        f"{format_qty(new_qty)} {unit}.",
        {
            "kind": "update_stock",
            "create_new": False,
            "inventory_id": item_id,
            "item_name": item_name,
            "stock_delta": delta,
            "quantity_before": current_qty,
        },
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


def _generate_bill_sku(conn: sqlite3.Connection, name: str) -> str:
    """Generate a unique SKU for a newly added item from a scanned paper bill."""
    prefix = re.sub(r"[^A-Z0-9]+", "", name.upper())[:6] or "ITEM"
    base = f"SKU-{prefix}"
    candidate = base
    suffix = 1
    while conn.execute(
        "SELECT 1 FROM inventory WHERE LOWER(TRIM(sku)) = LOWER(TRIM(?))",
        (candidate,),
    ).fetchone() is not None:
        suffix += 1
        candidate = f"{base}-{suffix}"
    return candidate


def _execute_record_bill(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    now_iso: str,
    unmatched_decisions: list[dict[str, Any]] | None = None,
    bill_mode: str | None = None,
) -> str:
    vendor_name = str(payload.get("vendor_name") or "Unknown Vendor").strip()
    raw_bill_number = payload.get("bill_number")
    bill_number = str(raw_bill_number).strip() if raw_bill_number else None
    raw_bill_date = payload.get("bill_date")
    bill_date = str(raw_bill_date).strip() if raw_bill_date else business_date()

    raw_mode = str(bill_mode or payload.get("bill_type") or "purchase").strip().lower()
    is_sale_bill = raw_mode == "sale"

    items = payload.get("items")
    items_list = [dict(i) for i in items if isinstance(i, dict)] if isinstance(items, list) else []

    subtotal = round(float(payload.get("subtotal", 0.0)), 2)
    tax = round(float(payload.get("tax", 0.0)), 2)
    total_amount = round(float(payload.get("total_amount", 0.0)), 2)
    if "is_duplicate" in payload:
        from aastra.services.bills import _detect_duplicate_bill
        duplicate, _ = _detect_duplicate_bill(
            conn, vendor_name=vendor_name, bill_number=bill_number, bill_date=bill_date,
            computed_total=total_amount, printed_total=payload.get("printed_total"),
        )
        if payload["is_duplicate"] or (duplicate and duplicate["id"] != payload.get("resolves_flagged_transaction_id")):
            raise HTTPException(status_code=409, detail="Bill already recorded. Cancel this duplicate.")
        if not items_list or any(i["quantity"] <= 0 or i["unit_price"] < 0 for i in items_list):
            raise HTTPException(status_code=409, detail="Invalid bill lines. Please scan again.")
    if total_amount <= 0:
        raise HTTPException(status_code=409, detail="Bill total must be positive.")

    # Validate any unmatched item decisions before mutating anything (applies in purchase mode).
    decisions_by_name: dict[str, dict[str, Any]] = {}
    if unmatched_decisions and not is_sale_bill:
        for dec in unmatched_decisions:
            if not isinstance(dec, dict):
                continue
            dec_name = str(dec.get("name") or "").strip().lower()
            if not dec_name:
                continue
            action_choice = str(dec.get("action") or "expense_only").strip().lower()
            if action_choice == "add_to_stock":
                raw_sp = dec.get("selling_price")
                if raw_sp is None or float(raw_sp) <= 0:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Selling price must be greater than zero to add '{dec.get('name')}' to stock.",
                    )
            decisions_by_name[dec_name] = dec

    # Apply Smart Split matched stock updates (+delta for purchase, -delta for sale).
    matched_updates = payload.get("matched_stock_updates")
    updated_sku_count = 0
    total_cogs = 0.0
    matched_by_name: dict[str, tuple[int, float]] = {}
    if isinstance(matched_updates, list):
        for upd in matched_updates:
            if not isinstance(upd, dict):
                continue
            inv_id = int(upd["inventory_id"])
            delta = round(float(upd.get("delta", 0.0)), 2)
            if delta <= 0:
                continue
            inv_row = conn.execute(
                "SELECT id, quantity, name, unit_cost FROM inventory WHERE id = ?",
                (inv_id,),
            ).fetchone()
            if inv_row is None:
                raise HTTPException(status_code=409, detail="A matched item was removed. Please scan again.")
            current_qty = float(inv_row["quantity"])
            if is_sale_bill:
                if current_qty < delta:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Insufficient stock for {inv_row['name']}: only {format_qty(current_qty)} "
                            f"available, cannot deduct {format_qty(delta)}."
                        ),
                    )
                new_qty = round(current_qty - delta, 2)
                signed_delta = -delta
                total_cogs = round(total_cogs + delta * float(inv_row["unit_cost"]), 2)
            else:
                new_qty = round(current_qty + delta, 2)
                signed_delta = delta
            conn.execute(
                "UPDATE inventory SET quantity = ?, updated_at = ? WHERE id = ?",
                (new_qty, now_iso, inv_id),
            )
            matched_by_name[str(inv_row["name"]).strip().lower()] = (inv_id, signed_delta)
            updated_sku_count += 1

    # Attach matched inventory_id/stock_delta onto the first matching bill line item.
    attached_matched_ids: set[int] = set()
    for line in items_list:
        line_key = str(line.get("name") or "").strip().lower()
        for inv_name_key, (inv_id, signed_delta) in matched_by_name.items():
            if inv_id in attached_matched_ids:
                continue
            if line_key == inv_name_key or inv_name_key in line_key or line_key in inv_name_key:
                line["inventory_id"] = inv_id
                line["stock_delta"] = signed_delta
                line["created_by_bill"] = False
                attached_matched_ids.add(inv_id)
                break

    # Handle opted-in unmatched items -> Add to Stock (purchase mode only; Expense Only creates no SKU).
    unmatched_items = payload.get("unmatched_items")
    added_sku_count = 0
    if not is_sale_bill and isinstance(unmatched_items, list) and decisions_by_name:
        for u_item in unmatched_items:
            if not isinstance(u_item, dict):
                continue
            u_name = str(u_item.get("name") or "").strip()
            dec = decisions_by_name.get(u_name.lower())
            if dec is None or str(dec.get("action") or "expense_only").strip().lower() != "add_to_stock":
                continue
            u_qty = round(float(u_item.get("quantity", 0.0)), 2)
            if u_qty <= 0:
                continue
            u_cost = round(float(u_item.get("unit_price", 0.0)), 2)
            u_selling_price = round(float(dec["selling_price"]), 2)
            u_unit = str(dec.get("unit") or "pcs").strip() or "pcs"
            u_category = str(dec.get("category") or "General").strip() or "General"
            u_reorder = round(float(dec.get("reorder_threshold") or 5.0), 2)

            existing_inv = conn.execute(
                "SELECT id, quantity FROM inventory WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))",
                (u_name,),
            ).fetchone()
            if existing_inv is not None:
                inv_id = int(existing_inv["id"])
                new_qty = round(float(existing_inv["quantity"]) + u_qty, 2)
                conn.execute(
                    "UPDATE inventory SET quantity = ?, unit_cost = ?, selling_price = ?, updated_at = ? WHERE id = ?",
                    (new_qty, u_cost, u_selling_price, now_iso, inv_id),
                )
                created_flag = False
            else:
                sku = _generate_bill_sku(conn, u_name)
                cursor = conn.execute(
                    """
                    INSERT INTO inventory (
                        sku, name, category, quantity, unit,
                        unit_cost, selling_price, reorder_threshold,
                        supplier_name, supplier_contact, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sku,
                        u_name,
                        u_category,
                        u_qty,
                        u_unit,
                        u_cost,
                        u_selling_price,
                        u_reorder,
                        vendor_name,
                        "",
                        now_iso,
                    ),
                )
                inv_id = int(cursor.lastrowid or 0)
                created_flag = True

            for line in items_list:
                if str(line.get("name") or "").strip().lower() == u_name.lower() and "inventory_id" not in line:
                    line["inventory_id"] = inv_id
                    line["stock_delta"] = u_qty
                    line["created_by_bill"] = created_flag
                    break
            added_sku_count += 1

    items_json = json.dumps(items_list)

    bill_image_path = (
        str(payload["bill_image_path"]) if payload.get("bill_image_path") else None
    )
    had_discrepancies = bool(payload.get("had_discrepancies", False))
    audit_notes = str(payload.get("audit_notes") or "Paper bill confirmed.").strip()
    resolves_flagged_id = payload.get("resolves_flagged_transaction_id")
    audit_status = "corrected" if (had_discrepancies or resolves_flagged_id is not None) else "verified"

    updated_flagged = False
    if not is_sale_bill and resolves_flagged_id is not None:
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
        if is_sale_bill:
            party_name = vendor_name if vendor_name.lower() != "unknown vendor" else "Walk-in Customer"
            cust_row = conn.execute(
                "SELECT id, total_purchases, total_paid, udharo_balance FROM customers WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))",
                (party_name,),
            ).fetchone()
            cust_id: int | None = None
            if cust_row is not None:
                cust_id = int(cust_row["id"])
                conn.execute(
                    "UPDATE customers SET total_purchases = ?, total_paid = ?, updated_at = ? WHERE id = ?",
                    (
                        round(float(cust_row["total_purchases"]) + total_amount, 2),
                        round(float(cust_row["total_paid"]) + total_amount, 2),
                        now_iso,
                        cust_id,
                    ),
                )
            tx_cursor = conn.execute(
                """
                INSERT INTO transactions (
                    type, vendor_or_customer, customer_id, payment_status,
                    paid_amount, udharo_amount, cost_of_goods_sold, items_json, subtotal, tax,
                    total_amount, bill_number, bill_date, bill_image_path,
                    audit_status, audit_notes, created_at
                ) VALUES (
                    'sale', ?, ?, 'paid', ?, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    party_name,
                    cust_id,
                    total_amount,
                    total_cogs,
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
            if cust_id is not None and cust_row is not None:
                conn.execute(
                    """
                    INSERT INTO customer_ledger (
                        customer_id, transaction_id, entry_type, items_json,
                        total_amount, paid_amount, udharo_delta, balance_after, notes, created_at
                    ) VALUES (?, ?, 'sale_paid', ?, ?, ?, 0.0, ?, ?, ?)
                    """,
                    (
                        cust_id,
                        int(tx_cursor.lastrowid or 0),
                        items_json,
                        total_amount,
                        total_amount,
                        float(cust_row["udharo_balance"]),
                        f"Scanned sale bill {bill_number or ''}".strip(),
                        now_iso,
                    ),
                )
        else:
            tx_type = str(payload.get("transaction_type") or "purchase")
            if tx_type not in ("purchase", "expense"):
                tx_type = "purchase"
            conn.execute(
                """
                INSERT INTO transactions (
                    type, vendor_or_customer, customer_id, payment_status,
                    paid_amount, udharo_amount, items_json, subtotal, tax,
                    total_amount, bill_number, bill_date, bill_image_path,
                    audit_status, audit_notes, created_at
                ) VALUES (
                    ?, ?, NULL, 'paid', ?, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    tx_type,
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

    # Resolve related bill_discrepancy alerts.
    resolved_alerts = 0
    if bill_number:
        resolved_alerts += _resolve_bill_discrepancy_alerts(conn, bill_number)
    if updated_flagged and resolved_alerts == 0 and vendor_name:
        resolved_alerts += _resolve_bill_discrepancy_alerts(conn, vendor_name)

    bill_label = "customer sale bill" if is_sale_bill else f"{audit_status} supplier bill"
    parts = [
        f"Confirmed. Saved {bill_label} for {vendor_name} totaling {format_npr_spoken(total_amount)}"
    ]
    total_touched = updated_sku_count + added_sku_count
    if total_touched > 0:
        verb = "deducted stock for" if is_sale_bill else "updated stock for"
        parts.append(
            f"and {verb} {total_touched} inventory "
            f"item{'s' if total_touched != 1 else ''}"
        )
    if resolved_alerts > 0:
        parts.append(
            f"while resolving {resolved_alerts} bill discrepancy "
            f"alert{'s' if resolved_alerts != 1 else ''}"
        )
    return " ".join(parts) + "."


def confirm_pending_action(
    db_path: Path,
    action_id: int,
    unmatched_decisions: list[dict[str, Any]] | None = None,
    bill_mode: str | None = None,
) -> ActionResolutionResponse:
    """Execute a staged Pending Action atomically in 1 click and return fresh state."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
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

        if action_type == "update_stock" and "new_quantity" in payload:
            preview = json.loads(row["diff_preview_json"])
            existing = conn.execute("SELECT quantity FROM inventory WHERE id=?", (payload["inventory_id"],)).fetchone()
            if existing and preview.get("quantity_before") != existing["quantity"]:
                raise HTTPException(status_code=409, detail="Stock changed. Review it and repeat the request.")
        undo_meta: dict[str, Any] = {}
        if action_type == "log_sale":
            spoken, undo_meta = _execute_log_sale(conn, payload, now_iso)
        elif action_type == "record_payment":
            spoken, undo_meta = _execute_record_payment(conn, payload, now_iso)
        elif action_type == "update_stock":
            spoken, undo_meta = _execute_update_stock(conn, payload, now_iso)
        elif action_type == "send_message":
            spoken = _execute_send_message(conn, payload)
        elif action_type == "record_bill":
            spoken = _execute_record_bill(
                conn,
                payload,
                now_iso,
                unmatched_decisions=unmatched_decisions,
                bill_mode=bill_mode,
            )
        else:
            raise HTTPException(
                status_code=409,
                detail=f"Action type '{action_type}' is not supported yet.",
            )

        conn.execute(
            "UPDATE pending_actions SET status = 'confirmed', undo_meta_json = ?, resolved_at = ? WHERE id = ?",
            (json.dumps(undo_meta), now_iso, action_id),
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
        conn.execute("BEGIN IMMEDIATE")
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


def _build_dashboard_snapshot(db_path: Path) -> DashboardStateSnapshot:
    inv_space = get_inventory_space(db_path)
    cust_space = get_customers_space(db_path)
    alerts_resp = get_active_alerts(db_path)
    return DashboardStateSnapshot(
        inventory_summary=inv_space.summary,
        customers_summary=cust_space.summary,
        alerts_summary=alerts_resp.summary,
        active_alerts=alerts_resp.alerts,
    )


def _recalculate_customer_from_ledger(conn: sqlite3.Connection, customer_id: int, now_iso: str) -> None:
    """Recompute customer running balance_after and aggregate totals from remaining ledger rows."""
    rows = conn.execute(
        """
        SELECT id, entry_type, total_amount, paid_amount, udharo_delta
        FROM customer_ledger
        WHERE customer_id = ?
        ORDER BY id ASC
        """,
        (customer_id,),
    ).fetchall()
    running_balance = 0.0
    total_purchases = 0.0
    total_paid = 0.0
    for row in rows:
        entry_type = str(row["entry_type"])
        amt = float(row["total_amount"] or 0.0)
        paid = float(row["paid_amount"] or 0.0)
        delta = float(row["udharo_delta"] or 0.0)
        running_balance = max(0.0, round(running_balance + delta, 2))
        if entry_type.startswith("sale_"):
            total_purchases = round(total_purchases + amt, 2)
        total_paid = round(total_paid + paid, 2)
        conn.execute(
            "UPDATE customer_ledger SET balance_after = ? WHERE id = ?",
            (running_balance, int(row["id"])),
        )
    conn.execute(
        """
        UPDATE customers
        SET udharo_balance = ?, total_purchases = ?, total_paid = ?, updated_at = ?
        WHERE id = ?
        """,
        (running_balance, total_purchases, total_paid, now_iso, customer_id),
    )


def execute_action_immediately(
    db_path: Path,
    *,
    action_type: PendingActionType,
    summary_text: str,
    payload: dict[str, Any],
    diff_preview: dict[str, Any],
) -> ActionResolutionResponse:
    """Stage and execute a Smart Hybrid action in a single atomic SQLite transaction."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO pending_actions (
                action_type, summary_text, payload_json, diff_preview_json,
                undo_meta_json, status, created_at, resolved_at
            ) VALUES (?, ?, ?, ?, '{}', 'pending', ?, NULL)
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
        action_id = int(cursor.lastrowid)

        undo_meta: dict[str, Any] = {}
        if action_type == "log_sale":
            spoken, undo_meta = _execute_log_sale(conn, payload, now_iso)
        elif action_type == "record_payment":
            spoken, undo_meta = _execute_record_payment(conn, payload, now_iso)
        elif action_type == "update_stock":
            spoken, undo_meta = _execute_update_stock(conn, payload, now_iso)
        else:
            raise HTTPException(
                status_code=409,
                detail=f"Action type '{action_type}' cannot be auto-executed.",
            )

        conn.execute(
            "UPDATE pending_actions SET status = 'confirmed', undo_meta_json = ?, resolved_at = ? WHERE id = ?",
            (json.dumps(undo_meta), now_iso, action_id),
        )
        sync_operational_alerts(conn)
        updated_row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        assert updated_row is not None
        action_model = _row_to_pending_action(updated_row)

    return ActionResolutionResponse(
        status="confirmed",
        action=action_model,
        dashboard_state=_build_dashboard_snapshot(db_path),
        hud_state="success",
        tts_text=sanitize_tts(spoken),
    )


def undo_confirmed_action(db_path: Path, action_id: int) -> ActionResolutionResponse:
    """Atomically reverse a previously confirmed action (sale, payment, or stock update)."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail=f"Action {action_id} was not found.",
            )

        status = str(row["status"])
        if status == "undone":
            raise HTTPException(
                status_code=409,
                detail=f"Action {action_id} has already been undone.",
            )
        if status != "confirmed":
            raise HTTPException(
                status_code=409,
                detail=f"Only confirmed actions can be undone (current status: {status}).",
            )

        action_type = str(row["action_type"])
        raw_meta = str(row["undo_meta_json"] or "{}") if "undo_meta_json" in row.keys() else "{}"
        try:
            meta = json.loads(raw_meta)
        except json.JSONDecodeError:
            meta = {}
        if not isinstance(meta, dict):
            meta = {}

        if action_type == "log_sale":
            tx_id = meta.get("transaction_id")
            inv_id = meta.get("inventory_id")
            stock_delta = float(meta.get("stock_delta", 0.0))
            customer_id = meta.get("customer_id")
            customer_created = bool(meta.get("customer_created", False))
            item_name = str(meta.get("item_name") or "item")

            if inv_id is not None and stock_delta != 0:
                conn.execute(
                    "UPDATE inventory SET quantity = round(quantity - ?, 2), updated_at = ? WHERE id = ?",
                    (stock_delta, now_iso, int(inv_id)),
                )

            if tx_id is not None:
                conn.execute("DELETE FROM customer_ledger WHERE transaction_id = ?", (int(tx_id),))
                conn.execute("DELETE FROM transactions WHERE id = ?", (int(tx_id),))

            if customer_id is not None:
                remaining_ledger = conn.execute(
                    "SELECT COUNT(*) AS c FROM customer_ledger WHERE customer_id = ?",
                    (int(customer_id),),
                ).fetchone()
                remaining_tx = conn.execute(
                    "SELECT COUNT(*) AS c FROM transactions WHERE customer_id = ?",
                    (int(customer_id),),
                ).fetchone()
                if (
                    customer_created
                    and (remaining_ledger["c"] if remaining_ledger else 0) == 0
                    and (remaining_tx["c"] if remaining_tx else 0) == 0
                ):
                    conn.execute("DELETE FROM customers WHERE id = ?", (int(customer_id),))
                else:
                    _recalculate_customer_from_ledger(conn, int(customer_id), now_iso)
            spoken = f"Undone. Reversed sale of {item_name} and restored stock and ledger totals."

        elif action_type == "record_payment":
            customer_id = meta.get("customer_id")
            amount = round(float(meta.get("amount", 0.0)), 2)
            tx_id = meta.get("transaction_id")
            ledger_id = meta.get("ledger_id")
            customer_name = str(meta.get("customer_name") or "customer")

            if tx_id is not None:
                conn.execute("DELETE FROM customer_ledger WHERE transaction_id = ?", (int(tx_id),))
                conn.execute("DELETE FROM transactions WHERE id = ?", (int(tx_id),))
            elif ledger_id is not None:
                conn.execute("DELETE FROM customer_ledger WHERE id = ?", (int(ledger_id),))

            if customer_id is not None:
                _recalculate_customer_from_ledger(conn, int(customer_id), now_iso)
            spoken = f"Undone. Reversed payment of {format_npr_spoken(amount)} from {customer_name}."

        elif action_type == "update_stock":
            inv_id = meta.get("inventory_id")
            item_name = str(meta.get("item_name") or "item")
            if meta.get("create_new") and inv_id is not None:
                conn.execute("DELETE FROM inventory WHERE id = ?", (int(inv_id),))
                spoken = f"Undone. Removed newly added inventory item {item_name}."
            elif inv_id is not None:
                stock_delta = float(meta.get("stock_delta", 0.0))
                if stock_delta != 0:
                    updated = conn.execute(
                        "UPDATE inventory SET quantity = round(quantity - ?, 2), updated_at = ? "
                        "WHERE id = ? AND quantity - ? >= 0",
                        (stock_delta, now_iso, int(inv_id), stock_delta),
                    )
                    if not updated.rowcount:
                        raise HTTPException(
                            status_code=409,
                            detail=f"Cannot undo stock change for {item_name}: stock would become negative.",
                        )
                spoken = f"Undone. Restored previous stock level for {item_name}."
            else:
                raise HTTPException(
                    status_code=409,
                    detail="This stock action cannot be undone automatically.",
                )
        else:
            raise HTTPException(
                status_code=409,
                detail=f"Undo is not supported for action type '{action_type}'.",
            )

        conn.execute(
            "UPDATE pending_actions SET status = 'undone', resolved_at = ? WHERE id = ?",
            (now_iso, action_id),
        )
        sync_operational_alerts(conn)
        updated_row = conn.execute(
            "SELECT * FROM pending_actions WHERE id = ?",
            (action_id,),
        ).fetchone()
        assert updated_row is not None
        action_model = _row_to_pending_action(updated_row)

    return ActionResolutionResponse(
        status="undone",
        action=action_model,
        dashboard_state=_build_dashboard_snapshot(db_path),
        hud_state="idle",
        tts_text=sanitize_tts(spoken),
    )

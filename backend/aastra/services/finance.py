"""Finance Space transactions view and deterministic NPR Loan-Readiness Engine."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from fastapi import HTTPException

from aastra.db import db_session
from aastra.formatting import business_date, format_npr, format_npr_spoken, sanitize_tts
from aastra.schemas import (
    AuditStatus,
    FactorImpact,
    HudState,
    LineItem,
    LoanFactorBreakdown,
    LoanImprovementAction,
    LoanReadinessResponse,
    LoanTier,
    PaymentStatus,
    TransactionCreateRequest,
    TransactionItemResponse,
    TransactionsSpaceResponse,
    TransactionsSummary,
    TransactionType,
)
from aastra.services.alerts import sync_operational_alerts


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def create_manual_transaction(
    db_path: Path, req: TransactionCreateRequest
) -> TransactionItemResponse:
    """Persist a manually entered transaction directly into SQLite and refresh alerts."""
    now_iso = _utc_now_iso()
    amount = round(float(req.amount), 2)
    vendor_or_customer = req.vendor_or_customer.strip() or (
        "Walk-in Customer" if req.type in ("sale", "customer_payment") else "Direct Vendor"
    )
    description = req.description.strip()
    bill_date = (req.bill_date or "").strip() or business_date()
    category_tag = f"[{req.category_label.strip()}] " if req.category_label else ""
    audit_notes = f"{category_tag}{description} (Source: {req.source})".strip()

    if req.payment_status != "paid" and (req.type != "sale" or vendor_or_customer.lower() in ("walk-in customer", "counter", "cash customer")):
        raise HTTPException(status_code=422, detail="Udharo requires a named customer sale.")
    if req.payment_status == "partial" and not 0 < round(req.paid_amount or 0, 2) < amount:
        raise HTTPException(status_code=422, detail="Check the amount paid.")
    if req.payment_status == "paid":
        paid_amount = amount
        udharo_amount = 0.0
    elif req.payment_status == "udharo":
        paid_amount = 0.0
        udharo_amount = amount
    else:
        paid_amount = round(
            max(0.0, min(amount, float(req.paid_amount if req.paid_amount is not None else 0.0))),
            2,
        )
        udharo_amount = round(amount - paid_amount, 2)

    items_json = json.dumps(
        [{"name": description, "quantity": 1.0, "unit_price": amount, "unit_cost": 0.0, "total": amount}]
    )
    cost_of_goods_sold = 0.0

    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if amount <= 0:
            raise HTTPException(status_code=422, detail="Minimum amount is Rs. 0.01.")
        if req.inventory_id is not None:
            item = conn.execute("SELECT * FROM inventory WHERE id=?", (req.inventory_id,)).fetchone()
            qty = round(req.quantity, 2)
            signs = {"Sale": -1, "Purchase Return": -1, "Purchase": 1, "Sales Return": 1}
            label = req.category_label or req.type.title()
            if not item or label not in signs or qty <= 0:
                raise HTTPException(status_code=422, detail="Check the item, category and quantity.")
            delta = signs[label] * qty
            if item["quantity"] + delta < 0:
                raise HTTPException(status_code=409, detail="Not enough stock for this transaction.")
            conn.execute("UPDATE inventory SET quantity=round(quantity+?,2), updated_at=? WHERE id=?",
                         (delta, now_iso, item["id"]))
            item_unit_cost = round(float(item["unit_cost"]), 2)
            if label in ("Sale", "Sales Return"):
                cost_of_goods_sold = round(item_unit_cost * qty, 2)
            items_json = json.dumps([{"inventory_id": item["id"], "name": item["name"], "unit": item["unit"],
                                      "quantity": qty, "unit_price": round(amount/qty, 2),
                                      "unit_cost": item_unit_cost,
                                      "total": amount, "stock_delta": delta}])
        customer_id: int | None = None
        if req.type == "sale" and vendor_or_customer.lower() not in (
            "walk-in customer",
            "counter",
            "cash customer",
        ):
            cust_row = conn.execute(
                "SELECT * FROM customers WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))",
                (vendor_or_customer,),
            ).fetchone()
            if cust_row is None:
                c_cur = conn.execute(
                    """
                    INSERT INTO customers (
                        name, phone, address, udharo_balance, total_purchases,
                        total_paid, notes, created_at, updated_at
                    ) VALUES (?, '', '', 0.0, 0.0, 0.0, 'Added from manual ledger entry.', ?, ?)
                    """,
                    (vendor_or_customer, now_iso, now_iso),
                )
                assert c_cur.lastrowid is not None
                customer_id = int(c_cur.lastrowid)
                cust_row = conn.execute(
                    "SELECT * FROM customers WHERE id = ?", (customer_id,)
                ).fetchone()
            else:
                customer_id = int(cust_row["id"])

        tx_cursor = conn.execute(
            """
            INSERT INTO transactions (
                type, vendor_or_customer, customer_id, payment_status,
                paid_amount, udharo_amount, items_json, subtotal, tax,
                total_amount, cost_of_goods_sold, bill_number, bill_date, bill_image_path,
                audit_status, audit_notes, created_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, NULL, ?, NULL, 'verified', ?, ?
            )
            """,
            (
                req.type,
                vendor_or_customer,
                customer_id,
                req.payment_status,
                paid_amount,
                udharo_amount,
                items_json,
                amount,
                amount,
                cost_of_goods_sold,
                bill_date,
                audit_notes,
                now_iso,
            ),
        )
        assert tx_cursor.lastrowid is not None
        tx_id = int(tx_cursor.lastrowid)

        if customer_id is not None and req.type == "sale":
            c_row = conn.execute(
                "SELECT * FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            if c_row is not None:
                new_udharo = round(float(c_row["udharo_balance"]) + udharo_amount, 2)
                new_purchases = round(float(c_row["total_purchases"]) + amount, 2)
                new_paid = round(float(c_row["total_paid"]) + paid_amount, 2)
                conn.execute(
                    """
                    UPDATE customers
                    SET udharo_balance = ?, total_purchases = ?, total_paid = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_udharo, new_purchases, new_paid, now_iso, customer_id),
                )
                entry_type = (
                    "sale_udharo"
                    if req.payment_status == "udharo"
                    else ("sale_partial" if req.payment_status == "partial" else "sale_paid")
                )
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
                        tx_id,
                        entry_type,
                        items_json,
                        amount,
                        paid_amount,
                        udharo_amount,
                        new_udharo,
                        description,
                        now_iso,
                    ),
                )

        sync_operational_alerts(conn)
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        assert row is not None

    return TransactionItemResponse(
        id=int(row["id"]),
        type=cast(TransactionType, str(row["type"])),
        vendor_or_customer=str(row["vendor_or_customer"]),
        customer_id=int(row["customer_id"]) if row["customer_id"] is not None else None,
        payment_status=cast(PaymentStatus, str(row["payment_status"])),
        paid_amount=round(float(row["paid_amount"]), 2),
        udharo_amount=round(float(row["udharo_amount"]), 2),
        items=_parse_line_items(str(row["items_json"])),
        subtotal=round(float(row["subtotal"]), 2),
        tax=round(float(row["tax"]), 2),
        total_amount=round(float(row["total_amount"]), 2),
        cost_of_goods_sold=round(float(row["cost_of_goods_sold"] or 0.0), 2),
        bill_number=str(row["bill_number"]) if row["bill_number"] is not None else None,
        bill_date=str(row["bill_date"]) if row["bill_date"] is not None else None,
        audit_status=cast(AuditStatus, str(row["audit_status"])),
        audit_notes=str(row["audit_notes"] or ""),
        created_at=str(row["created_at"]),
    )


def delete_transaction(db_path: Path, tx_id: int) -> None:
    """Delete a confirmed transaction and clean up linked customer ledger/balances."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        tx_row = conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
        if tx_row is None:
            raise HTTPException(
                status_code=404, detail=f"Transaction {tx_id} was not found."
            )

        for line in json.loads(tx_row["items_json"]):
            if "inventory_id" in line and line.get("stock_delta"):
                delta = float(line["stock_delta"])
                restored = conn.execute(
                    "UPDATE inventory SET quantity=round(quantity-?,2), updated_at=? WHERE id=? AND quantity>=?",
                    (delta, now_iso, line["inventory_id"], delta),
                )
                if not restored.rowcount:
                    raise HTTPException(status_code=409, detail="Cannot reverse this stock movement.")
                if line.get("created_by_bill"):
                    inv_check = conn.execute(
                        "SELECT quantity FROM inventory WHERE id = ?",
                        (line["inventory_id"],),
                    ).fetchone()
                    if inv_check is not None and float(inv_check["quantity"]) == 0.0:
                        conn.execute("DELETE FROM inventory WHERE id = ?", (line["inventory_id"],))
        customer_id = tx_row["customer_id"]
        if customer_id is not None:
            c_row = conn.execute(
                "SELECT * FROM customers WHERE id = ?", (int(customer_id),)
            ).fetchone()
            if c_row is not None:
                tx_type = str(tx_row["type"])
                if tx_type == "sale" and (float(tx_row["udharo_amount"]) > float(c_row["udharo_balance"]) or conn.execute(
                    "SELECT 1 FROM customer_ledger WHERE customer_id=? AND transaction_id>? AND balance_after<?",
                    (customer_id, tx_id, tx_row["udharo_amount"]),
                ).fetchone()):
                    raise HTTPException(status_code=409, detail="Reverse linked payments before deleting this sale.")
                if tx_type == "sale":
                    new_udharo = max(
                        0.0,
                        round(float(c_row["udharo_balance"]) - float(tx_row["udharo_amount"]), 2),
                    )
                    new_purchases = max(
                        0.0,
                        round(float(c_row["total_purchases"]) - float(tx_row["total_amount"]), 2),
                    )
                    new_paid = max(
                        0.0,
                        round(float(c_row["total_paid"]) - float(tx_row["paid_amount"]), 2),
                    )
                    conn.execute(
                        """
                        UPDATE customers
                        SET udharo_balance = ?, total_purchases = ?, total_paid = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (new_udharo, new_purchases, new_paid, now_iso, int(customer_id)),
                    )
                elif tx_type == "customer_payment":
                    new_udharo = round(
                        float(c_row["udharo_balance"]) + float(tx_row["paid_amount"]), 2
                    )
                    new_paid = max(
                        0.0,
                        round(float(c_row["total_paid"]) - float(tx_row["paid_amount"]), 2),
                    )
                    conn.execute(
                        """
                        UPDATE customers
                        SET udharo_balance = ?, total_paid = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (new_udharo, new_paid, now_iso, int(customer_id)),
                    )

        conn.execute("DELETE FROM customer_ledger WHERE transaction_id = ?", (tx_id,))
        if customer_id is not None:
            delta = tx_row["udharo_amount"] if tx_row["type"] == "sale" else -tx_row["paid_amount"]
            conn.execute("UPDATE customer_ledger SET balance_after=round(balance_after-?,2) WHERE customer_id=? AND transaction_id>?",
                         (delta, customer_id, tx_id))
        conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        sync_operational_alerts(conn)

MAX_ELIGIBLE_CREDIT_NPR = 1_500_000
DISCREPANCY_ALERT_PENALTY = 18
GOLD_MIN_HYGIENE = 85
GOLD_MIN_TRANSACTIONS = 5
SILVER_MIN_HYGIENE = 65


def _parse_line_items(raw_json: str) -> list[LineItem]:
    """Safely parse stored items_json into LineItem models."""
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    items: list[LineItem] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name", "")).strip()
        if not name:
            continue
        try:
            quantity = round(float(entry.get("quantity", 0.0)), 2)
            unit_price = round(float(entry.get("unit_price", 0.0)), 2)
            unit_cost = round(float(entry.get("unit_cost", 0.0)), 2)
            total = round(float(entry.get("total", 0.0)), 2)
        except (TypeError, ValueError):
            continue
        items.append(
            LineItem(
                unit=str(entry.get("unit", "")),
                name=name,
                quantity=quantity,
                unit_price=unit_price,
                unit_cost=unit_cost,
                total=total,
            )
        )
    return items


def _to_paisa(amount: float) -> int:
    return int(round(float(amount or 0.0) * 100))


def _row_cogs_paisa(
    row: sqlite3.Row,
    inv_cost_by_id: dict[int, float] | None = None,
    inv_cost_by_name: dict[str, float] | None = None,
) -> int:
    """Read stored COGS on a transaction row, falling back to items_json or current inventory unit_cost."""
    keys = row.keys()
    stored = float(row["cost_of_goods_sold"] or 0.0) if "cost_of_goods_sold" in keys else 0.0
    if stored > 0:
        return _to_paisa(stored)
    if "items_json" not in keys:
        return 0
    try:
        items = json.loads(str(row["items_json"] or "[]"))
    except json.JSONDecodeError:
        return 0
    if not isinstance(items, list):
        return 0
    total_paisa = 0
    for entry in items:
        if not isinstance(entry, dict):
            continue
        try:
            qty = float(entry.get("quantity", 0.0))
            uc = float(entry.get("unit_cost", 0.0))
        except (TypeError, ValueError):
            continue
        if uc <= 0 and qty > 0:
            inv_id = entry.get("inventory_id")
            if inv_cost_by_id and inv_id is not None:
                try:
                    uc = float(inv_cost_by_id.get(int(inv_id), 0.0))
                except (TypeError, ValueError):
                    uc = 0.0
            if uc <= 0 and inv_cost_by_name:
                uc = float(inv_cost_by_name.get(str(entry.get("name", "")).strip().lower(), 0.0))
        if uc > 0 and qty > 0:
            total_paisa += _to_paisa(qty * uc)
    return total_paisa


def compute_financial_kpis(
    rows: Sequence[sqlite3.Row],
    *,
    inv_cost_by_id: dict[int, float] | None = None,
    inv_cost_by_name: dict[str, float] | None = None,
) -> dict[str, float]:
    """Compute exact integer-paisa shop-owner accounting KPIs from transaction rows."""
    sales_paisa = 0
    sales_returns_paisa = 0
    purchases_paisa = 0
    purchase_returns_paisa = 0
    operating_expenses_paisa = 0
    other_income_paisa = 0
    cogs_paisa = 0
    cash_in_paisa = 0
    cash_out_paisa = 0

    for row in rows:
        keys = row.keys()
        tx_type = str(row["type"])
        notes = str(row["audit_notes"] or "")
        total_paisa = _to_paisa(float(row["total_amount"] or 0.0))
        paid_paisa = _to_paisa(float(row["paid_amount"])) if "paid_amount" in keys else total_paisa

        if notes.startswith("[Sales Return]"):
            sales_returns_paisa += total_paisa
            cogs_paisa -= _row_cogs_paisa(row, inv_cost_by_id, inv_cost_by_name)
            cash_out_paisa += paid_paisa
        elif notes.startswith("[Purchase Return]"):
            purchase_returns_paisa += total_paisa
            cash_in_paisa += paid_paisa
        elif notes.startswith("[Other Income]"):
            other_income_paisa += total_paisa
            cash_in_paisa += paid_paisa
        elif tx_type == "sale":
            sales_paisa += total_paisa
            cogs_paisa += _row_cogs_paisa(row, inv_cost_by_id, inv_cost_by_name)
            cash_in_paisa += paid_paisa
        elif tx_type == "customer_payment":
            cash_in_paisa += paid_paisa
        elif tx_type == "purchase":
            purchases_paisa += total_paisa
            cash_out_paisa += paid_paisa
        elif tx_type == "expense":
            operating_expenses_paisa += total_paisa
            cash_out_paisa += paid_paisa

    net_sales_paisa = sales_paisa - sales_returns_paisa
    net_purchases_paisa = purchases_paisa - purchase_returns_paisa
    net_cash_flow_paisa = cash_in_paisa - cash_out_paisa
    estimated_profit_paisa = net_sales_paisa - cogs_paisa - operating_expenses_paisa
    total_revenue_paisa = net_sales_paisa + other_income_paisa
    total_expenses_paisa = net_purchases_paisa + operating_expenses_paisa

    return {
        "net_sales_npr": round(net_sales_paisa / 100.0, 2),
        "purchases_npr": round(net_purchases_paisa / 100.0, 2),
        "operating_expenses_npr": round(operating_expenses_paisa / 100.0, 2),
        "other_income_npr": round(other_income_paisa / 100.0, 2),
        "cost_of_goods_sold_npr": round(cogs_paisa / 100.0, 2),
        "net_cash_flow_npr": round(net_cash_flow_paisa / 100.0, 2),
        "estimated_profit_npr": round(estimated_profit_paisa / 100.0, 2),
        "total_revenue_npr": round(total_revenue_paisa / 100.0, 2),
        "total_expenses_npr": round(total_expenses_paisa / 100.0, 2),
    }


def compute_pnl_totals(rows: Sequence[sqlite3.Row]) -> tuple[float, float, float]:
    """Compute (total_revenue, total_expenses, estimated_profit) in NPR from transaction rows."""
    kpis = compute_financial_kpis(rows)
    return (
        kpis["total_revenue_npr"],
        kpis["total_expenses_npr"],
        kpis["estimated_profit_npr"],
    )


def get_transactions_space(
    db_path: Path,
    *,
    tx_type: TransactionType | None = None,
    audit_status: AuditStatus | None = None,
) -> TransactionsSpaceResponse:
    """Return confirmed Transactions with NPR totals and optional filtering."""
    with db_session(db_path) as conn:
        all_rows = conn.execute(
            """
            SELECT
                id, type, vendor_or_customer, customer_id, payment_status,
                paid_amount, udharo_amount, items_json, subtotal, tax,
                total_amount, cost_of_goods_sold, bill_number, bill_date, audit_status,
                audit_notes, created_at
            FROM transactions
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()
        inv_costs = conn.execute("SELECT id, name, unit_cost FROM inventory").fetchall()
        inv_cost_by_id = {int(r["id"]): float(r["unit_cost"]) for r in inv_costs}
        inv_cost_by_name = {str(r["name"]).strip().lower(): float(r["unit_cost"]) for r in inv_costs}
        inv_row = conn.execute(
            "SELECT COALESCE(SUM(quantity * unit_cost), 0.0) AS asset_value FROM inventory"
        ).fetchone()
        cust_row = conn.execute(
            "SELECT COALESCE(SUM(udharo_balance), 0.0) AS receivables FROM customers"
        ).fetchone()

    kpis = compute_financial_kpis(
        all_rows, inv_cost_by_id=inv_cost_by_id, inv_cost_by_name=inv_cost_by_name
    )
    total_revenue = kpis["total_revenue_npr"]
    total_expenses = kpis["total_expenses_npr"]
    net_profit = kpis["estimated_profit_npr"]
    inventory_asset_value = round(float(inv_row["asset_value"]) if inv_row else 0.0, 2)
    receivables = round(float(cust_row["receivables"]) if cust_row else 0.0, 2)
    verified_count = sum(1 for r in all_rows if str(r["audit_status"]) == "verified")
    corrected_count = sum(1 for r in all_rows if str(r["audit_status"]) == "corrected")
    flagged_count = sum(1 for r in all_rows if str(r["audit_status"]) == "flagged")

    filtered_rows = [
        row
        for row in all_rows
        if (tx_type is None or str(row["type"]) == tx_type)
        and (audit_status is None or str(row["audit_status"]) == audit_status)
    ]

    transactions = [
        TransactionItemResponse(
            id=int(row["id"]),
            type=cast(TransactionType, str(row["type"])),
            vendor_or_customer=str(row["vendor_or_customer"]),
            customer_id=int(row["customer_id"]) if row["customer_id"] is not None else None,
            payment_status=cast(PaymentStatus, str(row["payment_status"])),
            paid_amount=round(float(row["paid_amount"]), 2),
            udharo_amount=round(float(row["udharo_amount"]), 2),
            items=_parse_line_items(str(row["items_json"])),
            subtotal=round(float(row["subtotal"]), 2),
            tax=round(float(row["tax"]), 2),
            total_amount=round(float(row["total_amount"]), 2),
            cost_of_goods_sold=round(float(row["cost_of_goods_sold"] or 0.0), 2),
            bill_number=str(row["bill_number"]) if row["bill_number"] is not None else None,
            bill_date=str(row["bill_date"]) if row["bill_date"] is not None else None,
            audit_status=cast(AuditStatus, str(row["audit_status"])),
            audit_notes=str(row["audit_notes"] or ""),
            created_at=str(row["created_at"]),
        )
        for row in filtered_rows
    ]

    summary = TransactionsSummary(
        total_transactions=len(all_rows),
        verified_count=verified_count,
        corrected_count=corrected_count,
        flagged_count=flagged_count,
        total_revenue_npr=total_revenue,
        total_expenses_npr=total_expenses,
        net_profit_npr=net_profit,
        net_sales_npr=kpis["net_sales_npr"],
        net_cash_flow_npr=kpis["net_cash_flow_npr"],
        estimated_profit_npr=kpis["estimated_profit_npr"],
        cost_of_goods_sold_npr=kpis["cost_of_goods_sold_npr"],
        operating_expenses_npr=kpis["operating_expenses_npr"],
        inventory_asset_value_npr=inventory_asset_value,
        receivables_npr=receivables,
    )

    hud_state: HudState = "alert" if flagged_count > 0 else "idle"
    flagged_clause = (
        f" {flagged_count} transaction{'s are' if flagged_count != 1 else ' is'} currently flagged."
        if flagged_count > 0
        else " All transactions are verified or corrected."
    )
    tts_text = sanitize_tts(
        f"Finance ledger loaded with {len(all_rows)} confirmed transactions. "
        f"Revenue is {format_npr_spoken(total_revenue)}, expenses are "
        f"{format_npr_spoken(total_expenses)}, and net profit is "
        f"{format_npr_spoken(net_profit)}.{flagged_clause}"
    )

    return TransactionsSpaceResponse(
        summary=summary,
        transactions=transactions,
        hud_state=hud_state,
        tts_text=tts_text,
    )


def _compute_eligible_credit(
    *,
    total_revenue: float,
    inventory_asset_value: float,
    hygiene_score: int,
) -> int:
    """Compute collateral-free NPR credit estimate capped at NPR 15,00,000."""
    base_capacity = 0.35 * max(0.0, total_revenue) + 0.25 * max(0.0, inventory_asset_value)
    estimate = round(base_capacity * (hygiene_score / 100.0))
    return max(0, min(MAX_ELIGIBLE_CREDIT_NPR, int(estimate)))


def _assign_loan_tier(
    *,
    hygiene_score: int,
    net_profit: float,
    total_transactions: int,
) -> LoanTier:
    """Assign Bronze, Silver, or Gold tier strictly per SPEC.md."""
    if (
        hygiene_score >= GOLD_MIN_HYGIENE
        and net_profit > 0
        and total_transactions >= GOLD_MIN_TRANSACTIONS
    ):
        return "Gold"
    if hygiene_score >= SILVER_MIN_HYGIENE and net_profit >= 0:
        return "Silver"
    return "Bronze"


def _build_loan_factors(
    *,
    hygiene_score: int,
    verified_or_corrected: int,
    total_transactions: int,
    unresolved_discrepancy_alerts: int,
    total_revenue: float,
    total_expenses: float,
    net_profit: float,
    profit_margin: float,
    inventory_asset_value: float,
    total_udharo_receivable: float,
    open_udharo_count: int,
) -> list[LoanFactorBreakdown]:
    """Build plain-English factor breakdowns explaining the Loan-Readiness Report."""
    hygiene_impact: FactorImpact = (
        "positive"
        if hygiene_score >= GOLD_MIN_HYGIENE
        else ("neutral" if hygiene_score >= SILVER_MIN_HYGIENE else "negative")
    )
    profit_impact: FactorImpact = (
        "positive" if net_profit > 0 else ("neutral" if net_profit == 0 else "negative")
    )
    udharo_impact: FactorImpact = (
        "positive"
        if total_udharo_receivable == 0
        else (
            "negative"
            if total_revenue > 0 and total_udharo_receivable > 0.35 * total_revenue
            else "neutral"
        )
    )
    tx_impact: FactorImpact = (
        "positive" if total_transactions >= GOLD_MIN_TRANSACTIONS else "neutral"
    )

    return [
        LoanFactorBreakdown(
            key="record_hygiene",
            label="Record Hygiene Score",
            value_display=f"{hygiene_score} / 100",
            impact=hygiene_impact,
            explanation=(
                f"{verified_or_corrected} of {total_transactions} confirmed transactions are "
                f"verified or corrected, with {unresolved_discrepancy_alerts} unresolved bill "
                f"discrepancy alert{'s' if unresolved_discrepancy_alerts != 1 else ''}."
            ),
        ),
        LoanFactorBreakdown(
            key="profitability",
            label="Profitability & Margin",
            value_display=f"{format_npr(net_profit)} ({profit_margin:.2f}% margin)",
            impact=profit_impact,
            explanation=(
                f"Confirmed sales revenue is {format_npr(total_revenue)} against "
                f"{format_npr(total_expenses)} in purchases and operating expenses."
            ),
        ),
        LoanFactorBreakdown(
            key="inventory_assets",
            label="Inventory Asset Value",
            value_display=format_npr(inventory_asset_value),
            impact="positive" if inventory_asset_value > 0 else "negative",
            explanation=(
                "Live stock on hand valued at unit cost contributes 25% weight toward your "
                "collateral-free credit capacity."
            ),
        ),
        LoanFactorBreakdown(
            key="udharo_receivable",
            label="Outstanding Customer Udharo",
            value_display=format_npr(total_udharo_receivable),
            impact=udharo_impact,
            explanation=(
                f"{open_udharo_count} customer{'s' if open_udharo_count != 1 else ''} currently "
                f"owe {format_npr(total_udharo_receivable)} in unpaid Udharo."
                if open_udharo_count > 0
                else "All customer Udharo balances are fully settled."
            ),
        ),
        LoanFactorBreakdown(
            key="transaction_history",
            label="Verified Transaction Depth",
            value_display=f"{total_transactions} transactions",
            impact=tx_impact,
            explanation=(
                f"Gold tier requires at least {GOLD_MIN_TRANSACTIONS} confirmed transactions "
                f"alongside a Record Hygiene Score of {GOLD_MIN_HYGIENE} or higher and positive profit."
            ),
        ),
    ]


def _build_improvement_actions(
    *,
    tier: LoanTier,
    total_revenue: float,
    inventory_asset_value: float,
    eligible_credit_npr: int,
    net_profit: float,
    total_transactions: int,
    unresolved_discrepancy_alerts: int,
    flagged_labels: list[str],
    total_udharo_receivable: float,
    open_udharo_count: int,
) -> list[LoanImprovementAction]:
    """Build concrete upgrade actions showing how to raise the score and unlock more credit."""
    actions: list[LoanImprovementAction] = []

    if unresolved_discrepancy_alerts > 0 or flagged_labels:
        credit_if_clean = _compute_eligible_credit(
            total_revenue=total_revenue,
            inventory_asset_value=inventory_asset_value,
            hygiene_score=100,
        )
        unlock_npr = max(0, credit_if_clean - eligible_credit_npr)
        bill_ref = f" ({', '.join(flagged_labels[:2])})" if flagged_labels else ""
        tier_upgrade_note = (
            " to upgrade from Silver to Gold tier"
            if tier == "Silver" and net_profit > 0 and total_transactions >= GOLD_MIN_TRANSACTIONS
            else " to boost your Record Hygiene Score to 100"
        )
        actions.append(
            LoanImprovementAction(
                id="resolve-bill-discrepancy",
                priority="high",
                title=f"Resolve flagged supplier bill discrepancy{bill_ref}",
                description=(
                    f"Upload and confirm the corrected bill{bill_ref}{tier_upgrade_note} "
                    f"and unlock an estimated {format_npr(unlock_npr)} in additional credit."
                ),
                estimated_credit_unlock_npr=unlock_npr,
                suggested_prompt="Show me active bill discrepancy alerts so I can fix them",
            )
        )

    if total_udharo_receivable > 0:
        actions.append(
            LoanImprovementAction(
                id="collect-open-udharo",
                priority="medium",
                title=f"Collect {format_npr(total_udharo_receivable)} in open customer Udharo",
                description=(
                    f"Follow up with the {open_udharo_count} customer"
                    f"{'s' if open_udharo_count != 1 else ''} carrying unpaid Udharo to strengthen "
                    "factory cashflow before applying for credit."
                ),
                estimated_credit_unlock_npr=0,
                suggested_prompt="Draft polite WhatsApp Udharo reminders for customers with unpaid balances",
            )
        )

    if total_transactions < GOLD_MIN_TRANSACTIONS:
        needed = GOLD_MIN_TRANSACTIONS - total_transactions
        actions.append(
            LoanImprovementAction(
                id="build-transaction-history",
                priority="high" if tier == "Bronze" else "medium",
                title=f"Confirm {needed} more verified transaction{'s' if needed != 1 else ''}",
                description=(
                    f"Gold tier requires at least {GOLD_MIN_TRANSACTIONS} confirmed transactions. "
                    f"Confirming {needed} more verified sale or supplier bill transaction"
                    f"{'s' if needed != 1 else ''} strengthens your lender-ready history."
                ),
                estimated_credit_unlock_npr=0,
                suggested_prompt="Show my current confirmed transactions",
            )
        )

    if net_profit <= 0:
        actions.append(
            LoanImprovementAction(
                id="improve-net-profit",
                priority="high",
                title="Bring factory net profit into positive territory",
                description=(
                    "Positive net profit is required for Gold tier eligibility. Review supplier "
                    "unit costs and focus on high-margin inventory items."
                ),
                estimated_credit_unlock_npr=0,
                suggested_prompt="Compare Nepal supplier prices to reduce restock costs",
            )
        )

    if not actions:
        remaining_headroom = max(0, MAX_ELIGIBLE_CREDIT_NPR - eligible_credit_npr)
        actions.append(
            LoanImprovementAction(
                id="grow-verified-sales",
                priority="low",
                title="Maintain 100% clean transactions and grow verified sales",
                description=(
                    f"Your factory is already in Gold tier with clean transactions. Confirming more "
                    f"verified sales and restocking fast movers can expand your eligible credit "
                    f"up to the {format_npr(MAX_ELIGIBLE_CREDIT_NPR)} cap "
                    f"({format_npr(remaining_headroom)} headroom remaining)."
                ),
                estimated_credit_unlock_npr=0,
                suggested_prompt="What are my top-moving items in the Business Pulse?",
            )
        )

    return actions


def get_loan_readiness_report(db_path: Path) -> LoanReadinessResponse:
    """Deterministically compute the NPR Loan-Readiness Report directly from SQLite."""
    with db_session(db_path) as conn:
        tx_rows = conn.execute(
            """
            SELECT type, total_amount, paid_amount, cost_of_goods_sold, items_json,
                   audit_notes, audit_status, bill_number, vendor_or_customer
            FROM transactions
            """
        ).fetchall()
        inv_costs = conn.execute("SELECT id, name, unit_cost FROM inventory").fetchall()
        inv_cost_by_id = {int(r["id"]): float(r["unit_cost"]) for r in inv_costs}
        inv_cost_by_name = {str(r["name"]).strip().lower(): float(r["unit_cost"]) for r in inv_costs}
        inv_row = conn.execute(
            """
            SELECT COALESCE(SUM(quantity * unit_cost), 0.0) AS asset_value
            FROM inventory
            """
        ).fetchone()
        cust_row = conn.execute(
            """
            SELECT
                COALESCE(SUM(udharo_balance), 0.0) AS total_udharo,
                SUM(CASE WHEN udharo_balance > 0 THEN 1 ELSE 0 END) AS open_udharo_count
            FROM customers
            """
        ).fetchone()
        discrepancy_row = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM alerts
            WHERE alert_type = 'bill_discrepancy' AND is_resolved = 0
            """
        ).fetchone()

    kpis = compute_financial_kpis(
        tx_rows, inv_cost_by_id=inv_cost_by_id, inv_cost_by_name=inv_cost_by_name
    )
    total_revenue = kpis["total_revenue_npr"]
    total_expenses = kpis["total_expenses_npr"]
    net_profit = kpis["estimated_profit_npr"]
    profit_margin = (
        round((net_profit / kpis["net_sales_npr"]) * 100.0, 2)
        if kpis["net_sales_npr"] > 0
        else 0.0
    )

    inventory_asset_value = round(float(inv_row["asset_value"]) if inv_row else 0.0, 2)
    total_udharo_receivable = round(float(cust_row["total_udharo"]) if cust_row else 0.0, 2)
    open_udharo_count = int(cust_row["open_udharo_count"] or 0) if cust_row else 0

    total_transactions = len(tx_rows)
    verified_or_corrected = sum(
        1 for r in tx_rows if str(r["audit_status"]) in ("verified", "corrected")
    )
    flagged_rows = [r for r in tx_rows if str(r["audit_status"]) == "flagged"]
    flagged_transactions = len(flagged_rows)
    flagged_labels = [str(r["bill_number"] or r["vendor_or_customer"]) for r in flagged_rows]
    unresolved_discrepancy_alerts = int(discrepancy_row["count"]) if discrepancy_row else 0

    if total_transactions == 0:
        hygiene_score = 0
    else:
        verified_pct = (verified_or_corrected / total_transactions) * 100.0
        raw_hygiene = round(
            verified_pct - (DISCREPANCY_ALERT_PENALTY * unresolved_discrepancy_alerts)
        )
        hygiene_score = max(0, min(100, int(raw_hygiene)))

    tier = _assign_loan_tier(
        hygiene_score=hygiene_score,
        net_profit=net_profit,
        total_transactions=total_transactions,
    )
    eligible_credit_npr = _compute_eligible_credit(
        total_revenue=total_revenue,
        inventory_asset_value=inventory_asset_value,
        hygiene_score=hygiene_score,
    )

    factors = _build_loan_factors(
        hygiene_score=hygiene_score,
        verified_or_corrected=verified_or_corrected,
        total_transactions=total_transactions,
        unresolved_discrepancy_alerts=unresolved_discrepancy_alerts,
        total_revenue=total_revenue,
        total_expenses=total_expenses,
        net_profit=net_profit,
        profit_margin=profit_margin,
        inventory_asset_value=inventory_asset_value,
        total_udharo_receivable=total_udharo_receivable,
        open_udharo_count=open_udharo_count,
    )
    improvement_actions = _build_improvement_actions(
        tier=tier,
        total_revenue=total_revenue,
        inventory_asset_value=inventory_asset_value,
        eligible_credit_npr=eligible_credit_npr,
        net_profit=net_profit,
        total_transactions=total_transactions,
        unresolved_discrepancy_alerts=unresolved_discrepancy_alerts,
        flagged_labels=flagged_labels,
        total_udharo_receivable=total_udharo_receivable,
        open_udharo_count=open_udharo_count,
    )

    if unresolved_discrepancy_alerts > 0 or tier == "Bronze":
        hud_state: HudState = "alert"
    elif tier == "Gold":
        hud_state = "success"
    else:
        hud_state = "idle"

    upgrade_spoken = ""
    if improvement_actions and improvement_actions[0].estimated_credit_unlock_npr > 0:
        upgrade_spoken = (
            f" Fixing your flagged bill can unlock an estimated "
            f"{format_npr_spoken(improvement_actions[0].estimated_credit_unlock_npr)} more."
        )

    tts_text = sanitize_tts(
        f"Your factory is currently in {tier} tier with a Record Hygiene Score of "
        f"{hygiene_score} out of 100 and an estimated eligible credit of "
        f"{format_npr_spoken(eligible_credit_npr)}. Net profit is "
        f"{format_npr_spoken(net_profit)}.{upgrade_spoken}"
    )

    return LoanReadinessResponse(
        total_revenue=total_revenue,
        total_expenses=total_expenses,
        net_profit=net_profit,
        profit_margin=profit_margin,
        net_sales=kpis["net_sales_npr"],
        net_cash_flow=kpis["net_cash_flow_npr"],
        estimated_profit=kpis["estimated_profit_npr"],
        cost_of_goods_sold=kpis["cost_of_goods_sold_npr"],
        operating_expenses=kpis["operating_expenses_npr"],
        inventory_asset_value=inventory_asset_value,
        total_udharo_receivable=total_udharo_receivable,
        total_transactions=total_transactions,
        verified_or_corrected_transactions=verified_or_corrected,
        flagged_transactions=flagged_transactions,
        unresolved_discrepancy_alerts=unresolved_discrepancy_alerts,
        record_hygiene_score=hygiene_score,
        tier=tier,
        eligible_credit_npr=eligible_credit_npr,
        max_credit_cap_npr=MAX_ELIGIBLE_CREDIT_NPR,
        factors=factors,
        improvement_actions=improvement_actions,
        hud_state=hud_state,
        tts_text=tts_text,
    )

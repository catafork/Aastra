"""Deterministic Business Pulse engine computed directly from live SQLite factory data."""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aastra.db import db_session
from aastra.formatting import format_npr, format_npr_spoken, format_qty, sanitize_tts
from aastra.schemas import (
    BusinessPulseResponse,
    BusinessPulseSuggestion,
    BusinessPulseSummary,
    HudState,
    SuggestionCategory,
    SuggestionPriority,
)

_PRIORITY_RANK: dict[SuggestionPriority, int] = {"high": 0, "medium": 1, "low": 2}
_CATEGORY_RANK: dict[SuggestionCategory, int] = {
    "bill_discrepancy": 0,
    "low_stock": 1,
    "udharo_collection": 2,
    "top_mover": 3,
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _recommended_reorder_qty(quantity: float, reorder_threshold: float) -> float:
    """Compute a practical reorder quantity to bring stock comfortably above threshold."""
    if reorder_threshold <= 0:
        return 10.0
    target = reorder_threshold * 2.0
    needed = max(target - quantity, reorder_threshold)
    return float(math.ceil(needed))


def get_business_pulse(db_path: Path) -> BusinessPulseResponse:
    """Compute prioritized, data-backed Business Pulse suggestions directly from SQLite."""
    with db_session(db_path) as conn:
        low_stock_rows = conn.execute(
            """
            SELECT id, sku, name, category, quantity, unit, reorder_threshold,
                   unit_cost, selling_price, supplier_name, supplier_contact
            FROM inventory
            WHERE quantity <= reorder_threshold
            ORDER BY
                CASE WHEN reorder_threshold > 0 THEN quantity / reorder_threshold ELSE 0 END ASC,
                name ASC
            """
        ).fetchall()

        all_inventory_rows = conn.execute(
            "SELECT id, sku, name, quantity, unit, reorder_threshold FROM inventory"
        ).fetchall()

        udharo_rows = conn.execute(
            """
            SELECT c.id, c.name, c.phone, c.udharo_balance, c.total_purchases,
                   c.total_paid, c.updated_at,
                   MIN(CASE WHEN cl.entry_type IN ('sale_udharo', 'sale_partial')
                            THEN cl.created_at ELSE NULL END) AS oldest_udharo_at
            FROM customers c
            LEFT JOIN customer_ledger cl ON cl.customer_id = c.id
            WHERE c.udharo_balance > 0
            GROUP BY c.id
            ORDER BY c.udharo_balance DESC, COALESCE(oldest_udharo_at, c.updated_at) ASC, c.name ASC
            """
        ).fetchall()

        discrepancy_alerts = conn.execute(
            """
            SELECT id, severity, message, created_at
            FROM alerts
            WHERE is_resolved = 0 AND alert_type = 'bill_discrepancy'
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()

        overdue_udharo_alerts = conn.execute(
            """
            SELECT message
            FROM alerts
            WHERE is_resolved = 0 AND alert_type = 'udharo_overdue'
            """
        ).fetchall()

        flagged_txs = conn.execute(
            """
            SELECT id, vendor_or_customer, bill_number, total_amount, audit_notes, created_at
            FROM transactions
            WHERE audit_status = 'flagged'
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()

        sale_rows = conn.execute(
            """
            SELECT items_json, total_amount
            FROM transactions
            WHERE type = 'sale'
            """
        ).fetchall()

    overdue_alert_blob = " ".join(str(r["message"]).lower() for r in overdue_udharo_alerts)
    inventory_by_lower: dict[str, dict[str, Any]] = {
        str(row["name"]).lower(): dict(row) for row in all_inventory_rows
    }

    suggestions: list[tuple[tuple[int, int, float, str], BusinessPulseSuggestion]] = []

    # 1. Unresolved bill discrepancies (highest operational & loan-hygiene urgency).
    covered_bill_numbers: set[str] = set()
    for alert in discrepancy_alerts:
        msg = str(alert["message"])
        for tx in flagged_txs:
            bill_no = str(tx["bill_number"] or "").strip()
            if bill_no and re.search(rf"(?<![A-Za-z0-9]){re.escape(bill_no)}(?![A-Za-z0-9])", msg):
                covered_bill_numbers.add(bill_no)
        card = BusinessPulseSuggestion(
            id=f"discrepancy-alert-{int(alert['id'])}",
            category="bill_discrepancy",
            priority="high",
            title="Resolve Flagged Supplier Bill Discrepancy",
            description=msg,
            recommended_action=(
                "Re-scan or upload the corrected supplier Bill and confirm the audited total "
                "to clear this discrepancy and raise your Record Hygiene Score."
            ),
            suggested_prompt="Show me active bill discrepancy alerts",
            metrics={
                "alert_id": int(alert["id"]),
                "severity": str(alert["severity"]),
                "created_at": str(alert["created_at"]),
            },
        )
        suggestions.append(((_PRIORITY_RANK["high"], _CATEGORY_RANK["bill_discrepancy"], 0.0, card.id), card))

    for tx in flagged_txs:
        bill_no = str(tx["bill_number"] or "").strip()
        if bill_no and bill_no in covered_bill_numbers:
            continue
        vendor = str(tx["vendor_or_customer"])
        amount = round(float(tx["total_amount"]), 2)
        bill_label = bill_no or f"Transaction #{int(tx['id'])}"
        card = BusinessPulseSuggestion(
            id=f"discrepancy-tx-{int(tx['id'])}",
            category="bill_discrepancy",
            priority="high",
            title=f"Audit Flagged Bill {bill_label}",
            description=(
                f"Flagged bill {bill_label} from {vendor} totaling {format_npr(amount)}. "
                f"{str(tx['audit_notes'] or '').strip()}"
            ).strip(),
            recommended_action="Upload the corrected paper Bill to verify math and resolve this discrepancy Alert.",
            suggested_prompt="Show me active bill discrepancy alerts",
            metrics={
                "transaction_id": int(tx["id"]),
                "vendor_name": vendor,
                "bill_number": bill_no or None,
                "total_amount_npr": amount,
            },
        )
        suggestions.append(((_PRIORITY_RANK["high"], _CATEGORY_RANK["bill_discrepancy"], 1.0, card.id), card))

    # 2. Low-stock Inventory Items.
    for row in low_stock_rows:
        qty = float(row["quantity"])
        threshold = float(row["reorder_threshold"])
        unit = str(row["unit"])
        unit_cost = float(row["unit_cost"])
        reorder_qty = _recommended_reorder_qty(qty, threshold)
        est_cost = round(reorder_qty * unit_cost, 2)
        ratio = (qty / threshold) if threshold > 0 else 0.0
        priority: SuggestionPriority = "high" if (qty <= 0 or qty < threshold) else "medium"

        card = BusinessPulseSuggestion(
            id=f"low-stock-{int(row['id'])}",
            category="low_stock",
            priority=priority,
            title=f"Restock {row['name']}",
            description=(
                f"{row['name']} is down to {format_qty(qty)} {unit} "
                f"(reorder threshold: {format_qty(threshold)} {unit}). "
                f"Current supplier: {row['supplier_name']}."
            ),
            recommended_action=(
                f"Compare Nepal supplier prices and reorder {format_qty(reorder_qty)} {unit} "
                f"(estimated {format_npr(est_cost)} at current unit cost)."
            ),
            suggested_prompt=f"Compare supplier prices for {row['name']}",
            metrics={
                "inventory_id": int(row["id"]),
                "sku": str(row["sku"]),
                "item_name": str(row["name"]),
                "current_quantity": qty,
                "reorder_threshold": threshold,
                "unit": unit,
                "recommended_reorder_quantity": reorder_qty,
                "estimated_reorder_cost_npr": est_cost,
                "supplier_name": str(row["supplier_name"]),
            },
        )
        suggestions.append(
            ((_PRIORITY_RANK[priority], _CATEGORY_RANK["low_stock"], ratio, str(row["name"]).lower()), card)
        )

    # 3. Highest & oldest Udharo balances.
    total_udharo_receivable = 0.0
    for row in udharo_rows:
        bal = round(float(row["udharo_balance"]), 2)
        total_udharo_receivable = round(total_udharo_receivable + bal, 2)
        cust_name = str(row["name"])
        oldest_at = str(row["oldest_udharo_at"] or row["updated_at"])
        is_overdue_alert = cust_name.lower() in overdue_alert_blob
        priority = "high" if (bal >= 5000.0 or is_overdue_alert) else "medium"

        card = BusinessPulseSuggestion(
            id=f"udharo-{int(row['id'])}",
            category="udharo_collection",
            priority=priority,
            title=f"Collect Udharo from {cust_name}",
            description=(
                f"{cust_name} has an open Udharo balance of {format_npr(bal)} "
                f"(oldest open entry: {oldest_at[:10]})."
            ),
            recommended_action=(
                f"Send a polite WhatsApp payment reminder to {cust_name} ({row['phone']}) "
                f"for {format_npr(bal)}."
            ),
            suggested_prompt=f"Draft a WhatsApp Udharo reminder for {cust_name}",
            metrics={
                "customer_id": int(row["id"]),
                "customer_name": cust_name,
                "udharo_balance_npr": bal,
                "oldest_udharo_at": oldest_at,
                "phone": str(row["phone"]),
            },
        )
        suggestions.append(
            ((_PRIORITY_RANK[priority], _CATEGORY_RANK["udharo_collection"], -bal, cust_name.lower()), card)
        )

    # 4. Top-moving items from confirmed sales.
    sales_agg: dict[str, dict[str, Any]] = {}
    for sale in sale_rows:
        try:
            items = json.loads(str(sale["items_json"]))
        except json.JSONDecodeError:
            continue
        if not isinstance(items, list):
            continue
        for entry in items:
            if not isinstance(entry, dict):
                continue
            raw_name = str(entry.get("name", "")).strip()
            if not raw_name:
                continue
            qty = float(entry.get("quantity") or 0.0)
            line_total = float(entry.get("total") or 0.0)
            if line_total <= 0 and qty > 0:
                line_total = round(qty * float(entry.get("unit_price") or 0.0), 2)
            key = raw_name.lower()
            bucket = sales_agg.setdefault(
                key,
                {"name": raw_name, "units_sold": 0.0, "revenue_npr": 0.0, "order_count": 0},
            )
            bucket["units_sold"] = round(float(bucket["units_sold"]) + qty, 2)
            bucket["revenue_npr"] = round(float(bucket["revenue_npr"]) + line_total, 2)
            bucket["order_count"] = int(bucket["order_count"]) + 1

    top_movers = sorted(
        sales_agg.values(),
        key=lambda b: (-float(b["revenue_npr"]), -float(b["units_sold"]), str(b["name"]).lower()),
    )[:2]

    for idx, mover in enumerate(top_movers, start=1):
        mover_name = str(mover["name"])
        units_sold = float(mover["units_sold"])
        revenue_npr = round(float(mover["revenue_npr"]), 2)
        inv_match = inventory_by_lower.get(mover_name.lower())
        unit_label = str(inv_match["unit"]) if inv_match else "units"
        stock_note = (
            f" Current stock: {format_qty(float(inv_match['quantity']))} {unit_label}."
            if inv_match
            else ""
        )
        card = BusinessPulseSuggestion(
            id=f"top-mover-{idx}",
            category="top_mover",
            priority="low",
            title=f"Keep Top Mover Stocked: {mover_name}",
            description=(
                f"{mover_name} is a top seller with {format_qty(units_sold)} {unit_label} sold "
                f"generating {format_npr(revenue_npr)}.{stock_note}"
            ),
            recommended_action=(
                f"Maintain healthy buffer stock for {mover_name} and monitor supplier pricing."
            ),
            suggested_prompt=f"Compare supplier prices for {mover_name}",
            metrics={
                "item_name": mover_name,
                "units_sold": units_sold,
                "revenue_npr": revenue_npr,
                "order_count": int(mover["order_count"]),
                "current_quantity": float(inv_match["quantity"]) if inv_match else None,
                "unit": unit_label,
            },
        )
        suggestions.append(
            ((_PRIORITY_RANK["low"], _CATEGORY_RANK["top_mover"], -revenue_npr, mover_name.lower()), card)
        )

    ordered_cards = [card for _, card in sorted(suggestions, key=lambda pair: pair[0])]

    high_count = sum(1 for c in ordered_cards if c.priority == "high")
    medium_count = sum(1 for c in ordered_cards if c.priority == "medium")
    low_count = sum(1 for c in ordered_cards if c.priority == "low")
    unresolved_discrepancies = sum(1 for c in ordered_cards if c.category == "bill_discrepancy")

    summary = BusinessPulseSummary(
        total_suggestions=len(ordered_cards),
        high_priority_count=high_count,
        medium_priority_count=medium_count,
        low_priority_count=low_count,
        low_stock_items_count=len(low_stock_rows),
        unresolved_discrepancies_count=unresolved_discrepancies,
        open_udharo_customers_count=len(udharo_rows),
        total_udharo_receivable_npr=total_udharo_receivable,
    )

    hud_state: HudState = (
        "alert"
        if (high_count > 0 or unresolved_discrepancies > 0 or len(low_stock_rows) > 0)
        else "idle"
    )

    if not ordered_cards:
        tts_text = "Your factory Business Pulse is clear with no urgent actions right now."
    else:
        parts: list[str] = [
            (
                f"Business Pulse found {summary.total_suggestions} action "
                f"item{'s' if summary.total_suggestions != 1 else ''}, including "
                f"{high_count} high priority."
            )
        ]
        if unresolved_discrepancies > 0:
            parts.append(
                f"{unresolved_discrepancies} bill "
                f"discrepanc{'ies need' if unresolved_discrepancies != 1 else 'y needs'} review."
            )
        if summary.low_stock_items_count > 0:
            parts.append(
                f"{summary.low_stock_items_count} "
                f"item{'s are' if summary.low_stock_items_count != 1 else ' is'} low on stock."
            )
        if total_udharo_receivable > 0:
            parts.append(
                f"Open Udharo totals {format_npr_spoken(total_udharo_receivable)}."
            )
        tts_text = " ".join(parts)

    return BusinessPulseResponse(
        generated_at=_utc_now_iso(),
        summary=summary,
        suggestions=ordered_cards,
        hud_state=hud_state,
        tts_text=sanitize_tts(tts_text),
    )


def format_pulse_for_prompt(pulse: BusinessPulseResponse) -> str:
    """Render a compact, grounded Business Pulse summary for AASTRA Brain system context."""
    s = pulse.summary
    top_cards = "; ".join(f"[{c.priority.upper()}] {c.title}" for c in pulse.suggestions[:5])
    return (
        f"Live Business Pulse: {s.unresolved_discrepancies_count} unresolved bill discrepancies, "
        f"{s.low_stock_items_count} low-stock items, {s.open_udharo_customers_count} customers with "
        f"open Udharo totaling {format_npr(s.total_udharo_receivable_npr)}. "
        f"Top priorities: {top_cards or 'None'}."
    )

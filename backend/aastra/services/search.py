"""Unified global search across Inventory, Customers, Suppliers, and Finance Spaces."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import cast

from aastra.db import db_session
from aastra.formatting import sanitize_tts
from aastra.schemas import (
    AuditStatus,
    FinanceSearchHit,
    PaymentStatus,
    SearchSpacesResult,
    SupplierSearchHit,
    TransactionType,
    UnifiedSearchResponse,
)
from aastra.services.customers import row_to_customer_summary
from aastra.services.inventory import row_to_inventory_item


def _escape_like(term: str) -> str:
    """Escape SQLite LIKE wildcards so literal % and _ match accurately."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _extract_item_names(items_json: str) -> list[str]:
    """Extract only Inventory Item name strings from a transaction's JSON line items."""
    try:
        parsed = json.loads(items_json)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(entry.get("name", "")) for entry in parsed if isinstance(entry, dict)]


def search_all_spaces(db_path: Path, query: str) -> UnifiedSearchResponse:
    """Search across Inventory, Customers, Suppliers, and Finance in one query."""
    cleaned = query.strip()
    if not cleaned:
        return UnifiedSearchResponse(
            query="",
            total_matches=0,
            spaces=SearchSpacesResult(inventory=[], customers=[], suppliers=[], finance=[]),
            hud_state="idle",
            tts_text="Enter a customer name, inventory item, category, or supplier to search.",
        )

    pattern = f"%{_escape_like(cleaned)}%"
    lowered = cleaned.lower()

    with db_session(db_path) as conn:
        inventory_rows = conn.execute(
            """
            SELECT
                id, sku, name, category, quantity, unit, reorder_threshold,
                unit_cost, selling_price, supplier_name, supplier_contact, updated_at
            FROM inventory
            WHERE
                name LIKE ? ESCAPE '\\'
                OR sku LIKE ? ESCAPE '\\'
                OR category LIKE ? ESCAPE '\\'
                OR supplier_name LIKE ? ESCAPE '\\'
                OR supplier_contact LIKE ? ESCAPE '\\'
            ORDER BY name ASC
            """,
            (pattern, pattern, pattern, pattern, pattern),
        ).fetchall()

        customer_rows = conn.execute(
            """
            SELECT
                id, name, phone, address, udharo_balance,
                total_purchases, total_paid, notes, party_type, is_favorite,
                created_at, updated_at
            FROM customers
            WHERE
                name LIKE ? ESCAPE '\\'
                OR phone LIKE ? ESCAPE '\\'
                OR address LIKE ? ESCAPE '\\'
                OR notes LIKE ? ESCAPE '\\'
            ORDER BY udharo_balance DESC, name ASC
            """,
            (pattern, pattern, pattern, pattern),
        ).fetchall()

        supplier_rows = conn.execute(
            """
            SELECT supplier_name, supplier_contact, name, category
            FROM inventory
            WHERE
                supplier_name LIKE ? ESCAPE '\\'
                OR supplier_contact LIKE ? ESCAPE '\\'
                OR name LIKE ? ESCAPE '\\'
                OR sku LIKE ? ESCAPE '\\'
                OR category LIKE ? ESCAPE '\\'
            ORDER BY supplier_name ASC, name ASC
            """,
            (pattern, pattern, pattern, pattern, pattern),
        ).fetchall()

        finance_rows = conn.execute(
            """
            SELECT
                id, type, vendor_or_customer, payment_status, total_amount,
                bill_number, bill_date, audit_status, audit_notes, items_json, created_at
            FROM transactions
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()

    inventory_hits = [row_to_inventory_item(row) for row in inventory_rows]
    customer_hits = [row_to_customer_summary(row) for row in customer_rows]

    supplier_contacts: dict[str, str] = {}
    supplier_items: dict[str, list[str]] = defaultdict(list)
    supplier_categories: dict[str, set[str]] = defaultdict(set)
    for row in supplier_rows:
        sup_name = str(row["supplier_name"])
        supplier_contacts[sup_name] = str(row["supplier_contact"])
        supplier_items[sup_name].append(str(row["name"]))
        supplier_categories[sup_name].add(str(row["category"]))

    supplier_hits = [
        SupplierSearchHit(
            supplier_name=sup_name,
            supplier_contact=supplier_contacts[sup_name],
            item_count=len(items),
            items=items,
            categories=sorted(supplier_categories[sup_name]),
        )
        for sup_name, items in supplier_items.items()
    ]

    finance_hits: list[FinanceSearchHit] = []
    for row in finance_rows:
        searchable_fields = [
            str(row["vendor_or_customer"]),
            str(row["bill_number"] or ""),
            str(row["type"]).replace("_", " "),
            str(row["payment_status"]),
            str(row["audit_status"]),
            str(row["audit_notes"]),
            *_extract_item_names(str(row["items_json"])),
        ]
        if any(lowered in field.lower() for field in searchable_fields):
            finance_hits.append(
                FinanceSearchHit(
                    id=int(row["id"]),
                    type=cast(TransactionType, str(row["type"])),
                    vendor_or_customer=str(row["vendor_or_customer"]),
                    payment_status=cast(PaymentStatus, str(row["payment_status"])),
                    total_amount=round(float(row["total_amount"]), 2),
                    bill_number=str(row["bill_number"]) if row["bill_number"] is not None else None,
                    bill_date=str(row["bill_date"]) if row["bill_date"] is not None else None,
                    audit_status=cast(AuditStatus, str(row["audit_status"])),
                    created_at=str(row["created_at"]),
                )
            )

    total_matches = (
        len(inventory_hits) + len(customer_hits) + len(supplier_hits) + len(finance_hits)
    )

    matched_spaces: list[str] = []
    if inventory_hits:
        matched_spaces.append("Inventory")
    if customer_hits:
        matched_spaces.append("Customers")
    if supplier_hits:
        matched_spaces.append("Suppliers")
    if finance_hits:
        matched_spaces.append("Finance")

    spoken_query = sanitize_tts(cleaned) or "your search"
    if total_matches == 0:
        tts_text = f"No matches found for {spoken_query} across your factory spaces."
    else:
        space_list = ", ".join(matched_spaces)
        tts_text = (
            f"Found {total_matches} match{'es' if total_matches != 1 else ''} for {spoken_query} "
            f"across {space_list}."
        )

    return UnifiedSearchResponse(
        query=cleaned,
        total_matches=total_matches,
        spaces=SearchSpacesResult(
            inventory=inventory_hits,
            customers=customer_hits,
            suppliers=supplier_hits,
            finance=finance_hits,
        ),
        hud_state="idle",
        tts_text=sanitize_tts(tts_text),
    )

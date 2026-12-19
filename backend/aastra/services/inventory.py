"""Inventory Space service: category grouping and computed low-stock indicators."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path

from aastra.db import db_session
from aastra.schemas import (
    HudState,
    InventoryCategoryGroup,
    InventoryItemResponse,
    InventorySpaceResponse,
    InventorySummary,
)


def row_to_inventory_item(row: sqlite3.Row) -> InventoryItemResponse:
    """Convert a SQLite inventory row into an InventoryItemResponse."""
    quantity = float(row["quantity"])
    reorder_threshold = float(row["reorder_threshold"])
    unit_cost = float(row["unit_cost"])
    return InventoryItemResponse(
        id=int(row["id"]),
        sku=str(row["sku"]),
        name=str(row["name"]),
        category=str(row["category"]),
        quantity=quantity,
        unit=str(row["unit"]),
        reorder_threshold=reorder_threshold,
        unit_cost=unit_cost,
        selling_price=float(row["selling_price"]),
        supplier_name=str(row["supplier_name"]),
        supplier_contact=str(row["supplier_contact"]),
        is_low_stock=quantity <= reorder_threshold,
        stock_value_npr=round(quantity * unit_cost, 2),
        updated_at=str(row["updated_at"]),
    )


def get_inventory_space(db_path: Path) -> InventorySpaceResponse:
    """Return all Inventory Items grouped by category with low-stock flags and summary counts."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                id, sku, name, category, quantity, unit, reorder_threshold,
                unit_cost, selling_price, supplier_name, supplier_contact, updated_at
            FROM inventory
            ORDER BY category ASC, name ASC
            """
        ).fetchall()

    grouped: dict[str, list[InventoryItemResponse]] = defaultdict(list)
    total_low_stock = 0
    total_value = 0.0

    for row in rows:
        item = row_to_inventory_item(row)
        if item.is_low_stock:
            total_low_stock += 1
        total_value += item.stock_value_npr
        grouped[item.category].append(item)

    categories = [
        InventoryCategoryGroup(
            category=category,
            item_count=len(items),
            low_stock_count=sum(1 for item in items if item.is_low_stock),
            items=items,
        )
        for category, items in grouped.items()
    ]

    total_items = len(rows)
    total_value_rounded = round(total_value, 2)
    hud_state: HudState = "alert" if total_low_stock > 0 else "idle"

    if total_low_stock > 0:
        tts_text = (
            f"Inventory loaded with {total_items} items across {len(categories)} categories. "
            f"{total_low_stock} items are currently low on stock."
        )
    else:
        tts_text = (
            f"Inventory loaded with {total_items} items across {len(categories)} categories. "
            "All stock levels are healthy."
        )

    return InventorySpaceResponse(
        summary=InventorySummary(
            total_items=total_items,
            total_categories=len(categories),
            low_stock_count=total_low_stock,
            total_inventory_value_npr=total_value_rounded,
        ),
        categories=categories,
        hud_state=hud_state,
        tts_text=tts_text,
    )

"""Inventory Space service: category grouping, low-stock indicators, and direct CRUD."""

from __future__ import annotations

import re
import secrets
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException

from aastra.db import db_session
from aastra.schemas import (
    HudState,
    InventoryCategoryGroup,
    InventoryCreateRequest,
    InventoryItemResponse,
    InventorySpaceResponse,
    InventorySummary,
    InventoryUpdateRequest,
)
from aastra.services.alerts import sync_operational_alerts


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _generate_unique_sku(conn: sqlite3.Connection, raw_sku: str, name: str) -> str:
    base = re.sub(r"[^A-Z0-9_-]", "", raw_sku.strip().upper().replace(" ", "-"))[:32]
    if len(base) < 2:
        prefix = re.sub(r"[^A-Z0-9]", "", name.upper())[:4] or "ITEM"
        base = f"SKU-{prefix}-{secrets.token_hex(2).upper()}"
    if raw_sku.strip() and conn.execute(
        "SELECT 1 FROM inventory WHERE LOWER(TRIM(sku)) = LOWER(?)", (base,)
    ).fetchone():
        raise HTTPException(status_code=409, detail=f"SKU '{base}' already exists.")
    candidate = base
    suffix = 1
    while conn.execute(
        "SELECT 1 FROM inventory WHERE LOWER(TRIM(sku)) = LOWER(?)", (candidate,)
    ).fetchone():
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def create_inventory_item(
    db_path: Path, req: InventoryCreateRequest
) -> InventoryItemResponse:
    """Create a new Inventory Item directly in SQLite and refresh alerts."""
    now_iso = _utc_now_iso()
    name = " ".join(req.name.split())
    category = req.category.strip() or "General"
    unit = req.unit.strip() or "units"
    supplier_name = req.supplier_name.strip() or "Local Supplier"
    supplier_contact = req.supplier_contact.strip()
    selling_price = round(float(req.selling_price), 2)
    unit_cost = (
        round(float(req.unit_cost), 2)
        if req.unit_cost is not None
        else 0.0
    )
    quantity = round(float(req.quantity), 2)
    reorder_threshold = round(float(req.reorder_threshold), 2)

    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(
            "SELECT 1 FROM inventory WHERE LOWER(TRIM(name)) = LOWER(?)",
            (name,),
        ).fetchone():
            raise HTTPException(
                status_code=409,
                detail=f"An inventory item named '{name}' already exists. Edit its stock instead.",
            )
        cleaned_raw_sku = re.sub(r"[^A-Z0-9_-]", "", req.sku.strip().upper().replace(" ", "-"))[:32]
        if cleaned_raw_sku and conn.execute(
            "SELECT 1 FROM inventory WHERE LOWER(TRIM(sku)) = LOWER(?)",
            (cleaned_raw_sku,),
        ).fetchone():
            raise HTTPException(
                status_code=409,
                detail=f"SKU '{cleaned_raw_sku}' already exists. Use a different SKU or edit the existing item.",
            )

        sku = _generate_unique_sku(conn, req.sku, name)
        try:
            cursor = conn.execute(
                """
                INSERT INTO inventory (
                    sku, name, category, quantity, unit, reorder_threshold,
                    unit_cost, selling_price, supplier_name, supplier_contact, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sku,
                    name,
                    category,
                    quantity,
                    unit,
                    reorder_threshold,
                    unit_cost,
                    selling_price,
                    supplier_name,
                    supplier_contact,
                    now_iso,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail="That inventory item name or SKU already exists. Edit the existing item instead.",
            ) from exc
        assert cursor.lastrowid is not None
        sync_operational_alerts(conn)
        row = conn.execute(
            "SELECT * FROM inventory WHERE id = ?", (int(cursor.lastrowid),)
        ).fetchone()
        assert row is not None
        return row_to_inventory_item(row)


def update_inventory_item(
    db_path: Path, item_id: int, req: InventoryUpdateRequest
) -> InventoryItemResponse:
    """Update stock or metadata for an existing Inventory Item in SQLite."""
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT * FROM inventory WHERE id = ?", (item_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(
                status_code=404, detail=f"Inventory item {item_id} was not found."
            )

        if req.expected_quantity is not None and existing["quantity"] != req.expected_quantity:
            raise HTTPException(status_code=409, detail="Stock changed. Refresh before adjusting.")
        name = " ".join(req.name.split()) if req.name is not None else str(existing["name"])
        if conn.execute(
            "SELECT 1 FROM inventory WHERE LOWER(TRIM(name)) = LOWER(?) AND id != ?",
            (name, item_id),
        ).fetchone():
            raise HTTPException(
                status_code=409,
                detail=f"An inventory item named '{name}' already exists.",
            )

        if req.sku is not None:
            sku = re.sub(r"[^A-Z0-9_-]", "", req.sku.strip().upper().replace(" ", "-"))[:32]
            if len(sku) < 2:
                raise HTTPException(
                    status_code=422,
                    detail="SKU must contain at least 2 letters, numbers, dashes, or underscores.",
                )
            if conn.execute(
                "SELECT 1 FROM inventory WHERE LOWER(TRIM(sku)) = LOWER(?) AND id != ?",
                (sku, item_id),
            ).fetchone():
                raise HTTPException(
                    status_code=409,
                    detail=f"SKU '{sku}' is already assigned to another item.",
                )
        else:
            sku = str(existing["sku"])

        category = req.category.strip() if req.category is not None else str(existing["category"])
        quantity = (
            round(float(req.quantity), 2)
            if req.quantity is not None
            else float(existing["quantity"])
        )
        unit = req.unit.strip() if req.unit is not None else str(existing["unit"])
        reorder_threshold = (
            round(float(req.reorder_threshold), 2)
            if req.reorder_threshold is not None
            else float(existing["reorder_threshold"])
        )
        unit_cost = (
            round(float(req.unit_cost), 2)
            if req.unit_cost is not None
            else float(existing["unit_cost"])
        )
        selling_price = (
            round(float(req.selling_price), 2)
            if req.selling_price is not None
            else float(existing["selling_price"])
        )
        supplier_name = (
            req.supplier_name.strip()
            if req.supplier_name is not None and req.supplier_name.strip()
            else str(existing["supplier_name"])
        )
        supplier_contact = (
            req.supplier_contact.strip()
            if req.supplier_contact is not None
            else str(existing["supplier_contact"])
        )

        try:
            conn.execute(
                """
                UPDATE inventory
                SET sku = ?, name = ?, category = ?, quantity = ?, unit = ?,
                    reorder_threshold = ?, unit_cost = ?, selling_price = ?,
                    supplier_name = ?, supplier_contact = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    sku,
                    name,
                    category,
                    quantity,
                    unit,
                    reorder_threshold,
                    unit_cost,
                    selling_price,
                    supplier_name,
                    supplier_contact,
                    now_iso,
                    item_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail="That inventory item name or SKU already exists.",
            ) from exc
        sync_operational_alerts(conn)
        row = conn.execute(
            "SELECT * FROM inventory WHERE id = ?", (item_id,)
        ).fetchone()
        assert row is not None
        return row_to_inventory_item(row)


def delete_inventory_item(db_path: Path, item_id: int) -> None:
    """Delete an Inventory Item from SQLite and refresh alerts."""
    with db_session(db_path) as conn:
        cursor = conn.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404, detail=f"Inventory item {item_id} was not found."
            )
        sync_operational_alerts(conn)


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

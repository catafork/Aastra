"""Deterministic local Nepal Supplier Catalog and offline price research engine."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aastra.db import db_session
from aastra.formatting import format_npr, format_npr_spoken, format_qty, sanitize_tts
from aastra.schemas import (
    MatchedInventorySummary,
    SupplierQuoteOption,
    SupplierResearchResponse,
)


@dataclass(frozen=True)
class CatalogSupplierEntry:
    """Static Nepal wholesale supplier offer for deterministic offline comparison."""

    supplier_name: str
    city: str
    contact: str
    unit_price_npr: float
    min_order_qty: float
    lead_time_days: int
    notes: str


# Deterministic local Nepal Supplier Catalog keyed by seeded SKU.
NEPAL_SUPPLIER_CATALOG_BY_SKU: dict[str, tuple[CatalogSupplierEntry, ...]] = {
    "BEV-001": (
        CatalogSupplierEntry(
            supplier_name="Kalimati Beverage Wholesale",
            city="Kathmandu",
            contact="+977-9801112201",
            unit_price_npr=90.0,
            min_order_qty=15.0,
            lead_time_days=1,
            notes="Direct Kathmandu Valley distributor with same-day/next-day van delivery.",
        ),
        CatalogSupplierEntry(
            supplier_name="Himalayan Beverage Distributors",
            city="Lalitpur",
            contact="+977-9801122334",
            unit_price_npr=95.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="Current factory supplier; flexible 7-day credit available.",
        ),
        CatalogSupplierEntry(
            supplier_name="Narayangadh Drinks Depot",
            city="Chitwan",
            contact="+977-9855011223",
            unit_price_npr=88.0,
            min_order_qty=40.0,
            lead_time_days=2,
            notes="Lowest bulk rate for 40+ packs via highway cargo.",
        ),
    ),
    "BEV-002": (
        CatalogSupplierEntry(
            supplier_name="Patan Juice & Dairy Mart",
            city="Lalitpur",
            contact="+977-9801213344",
            unit_price_npr=198.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="Fresh stock rotation from Lalitpur cold depot.",
        ),
        CatalogSupplierEntry(
            supplier_name="Himalayan Beverage Distributors",
            city="Lalitpur",
            contact="+977-9801122334",
            unit_price_npr=210.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="Current supplier with consolidated beverage delivery.",
        ),
        CatalogSupplierEntry(
            supplier_name="Bhaktapur Refreshments Wholesale",
            city="Bhaktapur",
            contact="+977-9841225566",
            unit_price_npr=202.0,
            min_order_qty=12.0,
            lead_time_days=2,
            notes="Reliable backup stockist for juice cartons.",
        ),
    ),
    "BEV-003": (
        CatalogSupplierEntry(
            supplier_name="Kathmandu Bottlers Pvt. Ltd.",
            city="Kathmandu",
            contact="+977-9801223344",
            unit_price_npr=180.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="Current factory-direct bottler in Balaju Industrial Area.",
        ),
        CatalogSupplierEntry(
            supplier_name="Balaju Aqua Wholesale",
            city="Kathmandu",
            contact="+977-9801299887",
            unit_price_npr=172.0,
            min_order_qty=15.0,
            lead_time_days=1,
            notes="Competitive bulk water case pricing across Ring Road.",
        ),
        CatalogSupplierEntry(
            supplier_name="Hetauda Spring Supply",
            city="Hetauda",
            contact="+977-9855099881",
            unit_price_npr=168.0,
            min_order_qty=30.0,
            lead_time_days=2,
            notes="Best rate for 30+ case truckloads.",
        ),
    ),
    "SNK-001": (
        CatalogSupplierEntry(
            supplier_name="Balkhu Bakery & Biscuit Wholesale",
            city="Kathmandu",
            contact="+977-9801345566",
            unit_price_npr=16.5,
            min_order_qty=50.0,
            lead_time_days=1,
            notes="Direct Kathmandu Valley distributor for biscuit packs.",
        ),
        CatalogSupplierEntry(
            supplier_name="Nepal Biscuit & Bakery Depot",
            city="Lalitpur",
            contact="+977-9801334455",
            unit_price_npr=18.0,
            min_order_qty=20.0,
            lead_time_days=1,
            notes="Current authorized distributor with low minimum order.",
        ),
        CatalogSupplierEntry(
            supplier_name="Biratnagar Fast-Moving Traders",
            city="Biratnagar",
            contact="+977-9852011224",
            unit_price_npr=16.0,
            min_order_qty=100.0,
            lead_time_days=3,
            notes="Factory-belt pricing for 100+ packet orders.",
        ),
    ),
    "SNK-002": (
        CatalogSupplierEntry(
            supplier_name="Balkhu Noodles & FMCG Mart",
            city="Kathmandu",
            contact="+977-9801477889",
            unit_price_npr=16.5,
            min_order_qty=30.0,
            lead_time_days=1,
            notes="High-turnover Balkhu wholesale rate; saves Rs. 1.50 per packet.",
        ),
        CatalogSupplierEntry(
            supplier_name="CG Foods Wholesale Hub",
            city="Lalitpur",
            contact="+977-9801334455",
            unit_price_npr=18.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="Current manufacturer-linked distributor.",
        ),
        CatalogSupplierEntry(
            supplier_name="Pokhara FMCG Distributors",
            city="Pokhara",
            contact="+977-9856022334",
            unit_price_npr=17.0,
            min_order_qty=25.0,
            lead_time_days=2,
            notes="Consistent availability for noodle lines.",
        ),
    ),
    "GRO-001": (
        CatalogSupplierEntry(
            supplier_name="Kalimati Edible Oil Exchange",
            city="Kathmandu",
            contact="+977-9801823456",
            unit_price_npr=228.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="In-valley bulk cooking oil rate; saves Rs. 12 per liter.",
        ),
        CatalogSupplierEntry(
            supplier_name="Birgunj Agro Traders",
            city="Birgunj",
            contact="+977-9801889900",
            unit_price_npr=240.0,
            min_order_qty=5.0,
            lead_time_days=2,
            notes="Current border-hub supplier with reliable grading.",
        ),
        CatalogSupplierEntry(
            supplier_name="Hetauda Oil & Grain Mills",
            city="Hetauda",
            contact="+977-9855088776",
            unit_price_npr=224.0,
            min_order_qty=20.0,
            lead_time_days=2,
            notes="Mill-gate bulk pricing for 20+ liter orders.",
        ),
    ),
    "DRY-001": (
        CatalogSupplierEntry(
            supplier_name="Balaju Cold Chain Dairy",
            city="Kathmandu",
            contact="+977-9801612345",
            unit_price_npr=268.0,
            min_order_qty=6.0,
            lead_time_days=1,
            notes="Chilled van delivery direct from Balaju depot.",
        ),
        CatalogSupplierEntry(
            supplier_name="Lalitpur Dairy Depot",
            city="Lalitpur",
            contact="+977-9801667788",
            unit_price_npr=280.0,
            min_order_qty=4.0,
            lead_time_days=1,
            notes="Current dairy depot with guaranteed fresh milk batches.",
        ),
        CatalogSupplierEntry(
            supplier_name="Kavre Fresh Milk & Butter",
            city="Banepa",
            contact="+977-9841668899",
            unit_price_npr=272.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="Daily Banepa-to-Kathmandu morning supply.",
        ),
    ),
    "DRY-002": (
        CatalogSupplierEntry(
            supplier_name="Ason Confectionery Wholesale",
            city="Kathmandu",
            contact="+977-9801712233",
            unit_price_npr=910.0,
            min_order_qty=8.0,
            lead_time_days=1,
            notes="Temperature-controlled storage with Rs. 40 savings per display box.",
        ),
        CatalogSupplierEntry(
            supplier_name="Kathmandu Confectionery Co.",
            city="Kathmandu",
            contact="+977-9801778899",
            unit_price_npr=950.0,
            min_order_qty=5.0,
            lead_time_days=1,
            notes="Current supplier with flexible small-batch orders.",
        ),
        CatalogSupplierEntry(
            supplier_name="Patan Sweet & Chocolate Hub",
            city="Lalitpur",
            contact="+977-9841774455",
            unit_price_npr=925.0,
            min_order_qty=10.0,
            lead_time_days=1,
            notes="Good backup for festive season demand spikes.",
        ),
    ),
    "RAW-001": (
        CatalogSupplierEntry(
            supplier_name="Birgunj Agro Traders",
            city="Birgunj",
            contact="+977-9801889900",
            unit_price_npr=4800.0,
            min_order_qty=5.0,
            lead_time_days=2,
            notes="Current border-hub sugar supplier with reliable grading.",
        ),
        CatalogSupplierEntry(
            supplier_name="Kalimati Commodity Exchange",
            city="Kathmandu",
            contact="+977-9801823456",
            unit_price_npr=4650.0,
            min_order_qty=6.0,
            lead_time_days=1,
            notes="In-valley bulk sugar stock; saves Rs. 150 per 50kg sack.",
        ),
        CatalogSupplierEntry(
            supplier_name="Hetauda Sugar & Grain Mills",
            city="Hetauda",
            contact="+977-9855088776",
            unit_price_npr=4580.0,
            min_order_qty=12.0,
            lead_time_days=2,
            notes="Mill-gate bulk pricing for 12+ sack orders.",
        ),
    ),
    "RAW-002": (
        CatalogSupplierEntry(
            supplier_name="Patan Packaging Works",
            city="Lalitpur",
            contact="+977-9801990011",
            unit_price_npr=45.0,
            min_order_qty=40.0,
            lead_time_days=1,
            notes="Current Patan Industrial Estate carton supplier.",
        ),
        CatalogSupplierEntry(
            supplier_name="Balaju Corrugated Box Factory",
            city="Kathmandu",
            contact="+977-9801933445",
            unit_price_npr=41.0,
            min_order_qty=50.0,
            lead_time_days=2,
            notes="Factory-direct 5-ply shipping cartons at Rs. 41 each.",
        ),
        CatalogSupplierEntry(
            supplier_name="Bhaktapur Paper & Board Mart",
            city="Bhaktapur",
            contact="+977-9841944556",
            unit_price_npr=43.0,
            min_order_qty=40.0,
            lead_time_days=1,
            notes="Quick valley turnaround for standard carton sizes.",
        ),
    ),
}

NEPAL_FALLBACK_SUPPLIERS: tuple[CatalogSupplierEntry, ...] = (
    CatalogSupplierEntry(
        supplier_name="Kalimati General Wholesale Hub",
        city="Kathmandu",
        contact="+977-9801001122",
        unit_price_npr=220.0,
        min_order_qty=10.0,
        lead_time_days=1,
        notes="Multi-category Kathmandu wholesale market supplier (indicative NPR quote).",
    ),
    CatalogSupplierEntry(
        supplier_name="Balkhu Trade & Supply Depot",
        city="Kathmandu",
        contact="+977-9801002233",
        unit_price_npr=235.0,
        min_order_qty=5.0,
        lead_time_days=1,
        notes="Low-minimum Nepal FMCG and factory supply wholesaler.",
    ),
    CatalogSupplierEntry(
        supplier_name="Birgunj National Distributors",
        city="Birgunj",
        contact="+977-9855003344",
        unit_price_npr=205.0,
        min_order_qty=25.0,
        lead_time_days=3,
        notes="Bulk highway-corridor wholesale rate for larger replenishment orders.",
    ),
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _match_inventory_item(
    inventory_rows: list[dict[str, Any]], query: str
) -> dict[str, Any] | None:
    """Match an Inventory Item by exact name/SKU, substring, or token overlap."""
    lowered = query.strip().lower()
    if not lowered:
        return None
    for row in inventory_rows:
        if str(row["name"]).lower() == lowered or str(row["sku"]).lower() == lowered:
            return row
    for row in inventory_rows:
        name_l = str(row["name"]).lower()
        if lowered in name_l or name_l in lowered:
            return row

    tokens = [tok for tok in re.findall(r"[a-z0-9]+", lowered) if len(tok) >= 3]
    best_row: dict[str, Any] | None = None
    best_score = 0
    for row in inventory_rows:
        name_l = str(row["name"]).lower()
        score = sum(1 for tok in tokens if tok in name_l)
        if score > best_score:
            best_score = score
            best_row = row
    return best_row if best_score > 0 else None


def _compute_reorder_quantity(matched_item: dict[str, Any] | None) -> float:
    if matched_item is None:
        return 20.0
    qty = float(matched_item["quantity"])
    threshold = float(matched_item["reorder_threshold"])
    if threshold <= 0:
        return 10.0
    if qty <= threshold:
        return float(math.ceil(max(threshold * 2.0 - qty, threshold)))
    return float(math.ceil(max(threshold, 10.0)))


def _catalog_entries_for_item(
    matched_item: dict[str, Any] | None,
) -> tuple[CatalogSupplierEntry, ...]:
    if matched_item is not None:
        sku = str(matched_item["sku"]).upper()
        if sku in NEPAL_SUPPLIER_CATALOG_BY_SKU:
            return NEPAL_SUPPLIER_CATALOG_BY_SKU[sku]

        # Build deterministic local quotes anchored to the item's live unit_cost.
        base_cost = float(matched_item["unit_cost"])
        if base_cost > 0:
            current_sup = str(matched_item["supplier_name"]) or "Current Factory Supplier"
            current_contact = str(matched_item["supplier_contact"]) or "+977-9801001122"
            return (
                CatalogSupplierEntry(
                    supplier_name="Kalimati General Wholesale Hub",
                    city="Kathmandu",
                    contact="+977-9801001122",
                    unit_price_npr=round(base_cost * 0.94, 2),
                    min_order_qty=10.0,
                    lead_time_days=1,
                    notes="Local Kathmandu wholesale benchmark (approx. 6% below current cost).",
                ),
                CatalogSupplierEntry(
                    supplier_name=current_sup,
                    city="Kathmandu",
                    contact=current_contact,
                    unit_price_npr=round(base_cost, 2),
                    min_order_qty=5.0,
                    lead_time_days=1,
                    notes="Current recorded factory supplier.",
                ),
                CatalogSupplierEntry(
                    supplier_name="Birgunj National Distributors",
                    city="Birgunj",
                    contact="+977-9855003344",
                    unit_price_npr=round(base_cost * 0.91, 2),
                    min_order_qty=25.0,
                    lead_time_days=3,
                    notes="Bulk highway-corridor wholesale rate for larger replenishment orders.",
                ),
            )
    return NEPAL_FALLBACK_SUPPLIERS


def research_nepal_suppliers(db_path: Path, item_query: str) -> SupplierResearchResponse:
    """Compare local Nepal Supplier Catalog prices, compute reorder estimates, and log to SQLite."""
    cleaned_query = item_query.strip()
    with db_session(db_path) as conn:
        inv_rows = [
            dict(row)
            for row in conn.execute(
                """
                SELECT id, sku, name, category, quantity, unit, reorder_threshold,
                       unit_cost, selling_price, supplier_name, supplier_contact
                FROM inventory
                ORDER BY name ASC
                """
            ).fetchall()
        ]

    matched_item = _match_inventory_item(inv_rows, cleaned_query)
    reorder_qty = _compute_reorder_quantity(matched_item)
    unit = str(matched_item["unit"]) if matched_item is not None else "units"
    current_unit_cost = (
        round(float(matched_item["unit_cost"]), 2) if matched_item is not None else None
    )
    current_supplier_lower = (
        str(matched_item["supplier_name"]).strip().lower() if matched_item is not None else ""
    )
    display_item_name = str(matched_item["name"]) if matched_item is not None else cleaned_query

    raw_entries = _catalog_entries_for_item(matched_item)

    quotes: list[SupplierQuoteOption] = []
    for entry in raw_entries:
        order_qty = max(reorder_qty, entry.min_order_qty)
        est_total = round(order_qty * entry.unit_price_npr, 2)
        savings: float | None = None
        if current_unit_cost is not None and current_unit_cost > 0:
            savings = round((current_unit_cost - entry.unit_price_npr) * order_qty, 2)
        quotes.append(
            SupplierQuoteOption(
                supplier_name=entry.supplier_name,
                city=entry.city,
                contact=entry.contact,
                unit_price_npr=entry.unit_price_npr,
                min_order_qty=entry.min_order_qty,
                lead_time_days=entry.lead_time_days,
                estimated_total_npr=est_total,
                savings_vs_current_npr=savings,
                notes=entry.notes,
                is_current_supplier=(entry.supplier_name.strip().lower() == current_supplier_lower),
            )
        )

    # Sort deterministically by estimated total NPR, then unit price, then lead time, then name.
    quotes.sort(
        key=lambda q: (
            q.estimated_total_npr,
            q.unit_price_npr,
            q.lead_time_days,
            q.supplier_name.lower(),
        )
    )
    best_option = quotes[0]
    best_order_qty = max(reorder_qty, best_option.min_order_qty)
    potential_savings = (
        max(0.0, best_option.savings_vs_current_npr)
        if best_option.savings_vs_current_npr is not None
        else 0.0
    )

    savings_clause = (
        f" (saving {format_npr(potential_savings)} vs current cost)"
        if potential_savings > 0
        else ""
    )
    recommended_action = (
        f"Reorder {format_qty(best_order_qty)} {unit} of {display_item_name} from "
        f"{best_option.supplier_name} ({best_option.city}) at "
        f"{format_npr(best_option.unit_price_npr)}/{unit} for an estimated "
        f"{format_npr(best_option.estimated_total_npr)}{savings_clause}."
    )
    log_summary = (
        f"Compared {len(quotes)} Nepal suppliers for {display_item_name}. "
        f"Best option: {best_option.supplier_name} at {format_npr(best_option.unit_price_npr)}/{unit} "
        f"(estimated total {format_npr(best_option.estimated_total_npr)} for "
        f"{format_qty(best_order_qty)} {unit})."
    )
    sources_payload = [
        {
            "supplier_name": q.supplier_name,
            "city": q.city,
            "contact": q.contact,
            "unit_price_npr": q.unit_price_npr,
            "min_order_qty": q.min_order_qty,
            "lead_time_days": q.lead_time_days,
            "estimated_total_npr": q.estimated_total_npr,
        }
        for q in quotes
    ]

    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO research_logs (
                query, summary, sources_json, recommended_action, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                cleaned_query,
                log_summary,
                json.dumps(sources_payload),
                recommended_action,
                now_iso,
            ),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("Failed to persist research log.")
        research_log_id = int(cursor.lastrowid)

    matched_summary = (
        MatchedInventorySummary(
            id=int(matched_item["id"]),
            sku=str(matched_item["sku"]),
            name=str(matched_item["name"]),
            category=str(matched_item["category"]),
            quantity=float(matched_item["quantity"]),
            reorder_threshold=float(matched_item["reorder_threshold"]),
            unit=unit,
            unit_cost=float(matched_item["unit_cost"]),
            selling_price=float(matched_item["selling_price"]),
            supplier_name=str(matched_item["supplier_name"]),
            is_low_stock=float(matched_item["quantity"]) <= float(matched_item["reorder_threshold"]),
        )
        if matched_item is not None
        else None
    )

    savings_spoken = (
        f" That saves {format_npr_spoken(potential_savings)} compared to your current cost."
        if potential_savings > 0
        else ""
    )
    tts_text = sanitize_tts(
        f"I compared {len(quotes)} local Nepal suppliers for {display_item_name}. "
        f"The best value is {best_option.supplier_name} in {best_option.city} at "
        f"{format_npr_spoken(best_option.unit_price_npr)} per {unit}, totaling "
        f"{format_npr_spoken(best_option.estimated_total_npr)} for "
        f"{format_qty(best_order_qty)} {unit}.{savings_spoken}"
    )

    return SupplierResearchResponse(
        query=cleaned_query,
        matched_inventory_item=matched_summary,
        recommended_reorder_quantity=reorder_qty,
        unit=unit,
        current_unit_cost_npr=current_unit_cost,
        suppliers=quotes,
        best_option=best_option,
        estimated_best_total_npr=best_option.estimated_total_npr,
        potential_savings_npr=potential_savings,
        recommended_action=recommended_action,
        research_log_id=research_log_id,
        hud_state="success",
        tts_text=tts_text,
    )

"""Deterministic minimal Nepal demo seed data in NPR and idempotent reset."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from aastra.db import db_session, init_schema

# Tables ordered child-first so deletion respects foreign key constraints.
ALL_TABLES: tuple[str, ...] = (
    "customer_ledger",
    "transactions",
    "customers",
    "inventory",
    "messages",
    "pending_actions",
    "alerts",
    "research_logs",
    "chat_history",
)

SEED_INVENTORY: tuple[dict[str, Any], ...] = (
    {
        "sku": "SNK-001",
        "name": "Biscuits",
        "category": "Snacks & Noodles",
        "quantity": 240.0,
        "unit": "packet",
        "reorder_threshold": 40.0,
        "unit_cost": 18.0,
        "selling_price": 25.0,
        "supplier_name": "Nepal Biscuit & Bakery Depot",
        "supplier_contact": "+977-9801345566",
        "updated_at": "2026-12-15T09:00:00Z",
    },
    {
        "sku": "DRY-001",
        "name": "Whole Milk",
        "category": "Dairy & Confectionery",
        "quantity": 24.0,
        "unit": "Gallon",
        "reorder_threshold": 6.0,
        "unit_cost": 280.0,
        "selling_price": 350.0,
        "supplier_name": "Lalitpur Dairy Depot",
        "supplier_contact": "+977-9801667788",
        "updated_at": "2026-12-15T09:05:00Z",
    },
    {
        "sku": "SNK-002",
        "name": "Wai Wai Noodles",
        "category": "Snacks & Noodles",
        "quantity": 12.0,
        "unit": "packet",
        "reorder_threshold": 20.0,
        "unit_cost": 18.0,
        "selling_price": 25.0,
        "supplier_name": "CG Foods Wholesale Hub",
        "supplier_contact": "+977-9801334455",
        "updated_at": "2026-12-15T09:10:00Z",
    },
    {
        "sku": "BEV-001",
        "name": "Frooti Pack",
        "category": "Beverages",
        "quantity": 48.0,
        "unit": "pack",
        "reorder_threshold": 20.0,
        "unit_cost": 95.0,
        "selling_price": 120.0,
        "supplier_name": "Himalayan Beverage Distributors",
        "supplier_contact": "+977-9801122334",
        "updated_at": "2026-12-15T09:15:00Z",
    },
    {
        "sku": "GRO-001",
        "name": "Cooking Oil",
        "category": "Groceries & Essentials",
        "quantity": 10.0,
        "unit": "liter",
        "reorder_threshold": 12.0,
        "unit_cost": 240.0,
        "selling_price": 290.0,
        "supplier_name": "Birgunj Agro Traders",
        "supplier_contact": "+977-9801889900",
        "updated_at": "2026-12-15T09:20:00Z",
    },
)

SEED_CUSTOMERS: tuple[dict[str, Any], ...] = (
    {
        "name": "Nitin Sharma",
        "phone": "+977-9841001122",
        "address": "Kalimati, Kathmandu",
        "udharo_balance": 0.0,
        "total_purchases": 1900.0,
        "total_paid": 1900.0,
        "notes": "Regular customer for biscuits and fresh milk.",
        "party_type": "customer",
        "is_favorite": 1,
        "created_at": "2026-12-01T08:00:00Z",
        "updated_at": "2026-12-10T10:30:00Z",
    },
    {
        "name": "Ramesh Traders",
        "phone": "+977-9841112233",
        "address": "New Road, Kathmandu",
        "udharo_balance": 0.0,
        "total_purchases": 3600.0,
        "total_paid": 3600.0,
        "notes": "Favourite wholesale retailer settling in cash.",
        "party_type": "retailer",
        "is_favorite": 1,
        "created_at": "2026-12-02T08:30:00Z",
        "updated_at": "2026-12-11T11:00:00Z",
    },
    {
        "name": "Sita Kirana Store",
        "phone": "+977-9841223344",
        "address": "Baneshwor, Kathmandu",
        "udharo_balance": 1450.0,
        "total_purchases": 1450.0,
        "total_paid": 0.0,
        "notes": "Small explicit Udharo balance on cooking oil order.",
        "party_type": "customer",
        "is_favorite": 0,
        "created_at": "2026-12-03T09:00:00Z",
        "updated_at": "2026-12-12T14:00:00Z",
    },
    {
        "name": "Himalayan Mart",
        "phone": "+977-9851334455",
        "address": "Jawalakhel, Lalitpur",
        "udharo_balance": 0.0,
        "total_purchases": 0.0,
        "total_paid": 0.0,
        "notes": "Retail trade partner in Lalitpur.",
        "party_type": "retailer",
        "is_favorite": 0,
        "created_at": "2026-12-04T09:30:00Z",
        "updated_at": "2026-12-13T16:15:00Z",
    },
)


def _insert_seed_data(conn: sqlite3.Connection) -> dict[str, int]:
    """Populate all tables with deterministic minimal Nepal demo data in NPR."""
    conn.executemany(
        """
        INSERT INTO inventory (
            sku, name, category, quantity, unit, reorder_threshold,
            unit_cost, selling_price, supplier_name, supplier_contact, updated_at
        ) VALUES (
            :sku, :name, :category, :quantity, :unit, :reorder_threshold,
            :unit_cost, :selling_price, :supplier_name, :supplier_contact, :updated_at
        )
        """,
        SEED_INVENTORY,
    )

    customer_ids: dict[str, int] = {}
    for customer in SEED_CUSTOMERS:
        cursor = conn.execute(
            """
            INSERT INTO customers (
                name, phone, address, udharo_balance, total_purchases,
                total_paid, notes, party_type, is_favorite, created_at, updated_at
            ) VALUES (
                :name, :phone, :address, :udharo_balance, :total_purchases,
                :total_paid, :notes, :party_type, :is_favorite, :created_at, :updated_at
            )
            """,
            customer,
        )
        assert cursor.lastrowid is not None
        customer_ids[customer["name"]] = cursor.lastrowid

    # 5 clean verified transactions: 2 paid sales, 1 explicit credit sale, 1 purchase, 1 expense.
    transactions: list[dict[str, Any]] = [
        {
            "type": "sale",
            "vendor_or_customer": "Nitin Sharma",
            "customer_id": customer_ids["Nitin Sharma"],
            "payment_status": "paid",
            "paid_amount": 1900.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Biscuits",
                        "unit": "packet",
                        "quantity": 20,
                        "unit_price": 25.0,
                        "unit_cost": 18.0,
                        "total": 500.0,
                    },
                    {
                        "name": "Whole Milk",
                        "unit": "Gallon",
                        "quantity": 4,
                        "unit_price": 350.0,
                        "unit_cost": 280.0,
                        "total": 1400.0,
                    },
                ]
            ),
            "subtotal": 1900.0,
            "tax": 0.0,
            "total_amount": 1900.0,
            "cost_of_goods_sold": 1480.0,
            "bill_number": "SAL-2026-001",
            "bill_date": "2026-12-10",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Cash sale verified.",
            "created_at": "2026-12-10T10:30:00Z",
        },
        {
            "type": "sale",
            "vendor_or_customer": "Ramesh Traders",
            "customer_id": customer_ids["Ramesh Traders"],
            "payment_status": "paid",
            "paid_amount": 3600.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Frooti Pack",
                        "unit": "pack",
                        "quantity": 30,
                        "unit_price": 120.0,
                        "unit_cost": 95.0,
                        "total": 3600.0,
                    }
                ]
            ),
            "subtotal": 3600.0,
            "tax": 0.0,
            "total_amount": 3600.0,
            "cost_of_goods_sold": 2850.0,
            "bill_number": "SAL-2026-002",
            "bill_date": "2026-12-11",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Cash sale verified.",
            "created_at": "2026-12-11T11:00:00Z",
        },
        {
            "type": "sale",
            "vendor_or_customer": "Sita Kirana Store",
            "customer_id": customer_ids["Sita Kirana Store"],
            "payment_status": "udharo",
            "paid_amount": 0.0,
            "udharo_amount": 1450.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Cooking Oil",
                        "unit": "liter",
                        "quantity": 5,
                        "unit_price": 290.0,
                        "unit_cost": 240.0,
                        "total": 1450.0,
                    }
                ]
            ),
            "subtotal": 1450.0,
            "tax": 0.0,
            "total_amount": 1450.0,
            "cost_of_goods_sold": 1200.0,
            "bill_number": "SAL-2026-003",
            "bill_date": "2026-12-12",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Credit sale recorded on explicit request.",
            "created_at": "2026-12-12T14:00:00Z",
        },
        {
            "type": "purchase",
            "vendor_or_customer": "Himalayan Beverage Distributors",
            "customer_id": None,
            "payment_status": "paid",
            "paid_amount": 1900.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Frooti Pack",
                        "unit": "pack",
                        "quantity": 20,
                        "unit_price": 95.0,
                        "total": 1900.0,
                    }
                ]
            ),
            "subtotal": 1900.0,
            "tax": 0.0,
            "total_amount": 1900.0,
            "cost_of_goods_sold": 0.0,
            "bill_number": "BILL-HBD-2026-019",
            "bill_date": "2026-12-13",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Supplier bill math verified.",
            "created_at": "2026-12-13T11:30:00Z",
        },
        {
            "type": "expense",
            "vendor_or_customer": "NEA Electricity & Local Delivery",
            "customer_id": None,
            "payment_status": "paid",
            "paid_amount": 850.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Shop Power & Local Delivery",
                        "quantity": 1,
                        "unit_price": 850.0,
                        "total": 850.0,
                    }
                ]
            ),
            "subtotal": 850.0,
            "tax": 0.0,
            "total_amount": 850.0,
            "cost_of_goods_sold": 0.0,
            "bill_number": "EXP-2026-001",
            "bill_date": "2026-12-14",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Operating utility and dispatch expense.",
            "created_at": "2026-12-14T17:00:00Z",
        },
    ]

    tx_ids: list[int] = []
    for tx in transactions:
        cursor = conn.execute(
            """
            INSERT INTO transactions (
                type, vendor_or_customer, customer_id, payment_status,
                paid_amount, udharo_amount, items_json, subtotal, tax,
                total_amount, cost_of_goods_sold, bill_number, bill_date, bill_image_path,
                audit_status, audit_notes, created_at
            ) VALUES (
                :type, :vendor_or_customer, :customer_id, :payment_status,
                :paid_amount, :udharo_amount, :items_json, :subtotal, :tax,
                :total_amount, :cost_of_goods_sold, :bill_number, :bill_date, :bill_image_path,
                :audit_status, :audit_notes, :created_at
            )
            """,
            tx,
        )
        assert cursor.lastrowid is not None
        tx_ids.append(cursor.lastrowid)

    # Customer ledger entries matching each customer's transactions and running credit balance.
    ledger_entries: list[dict[str, Any]] = [
        {
            "customer_id": customer_ids["Nitin Sharma"],
            "transaction_id": tx_ids[0],
            "entry_type": "sale_paid",
            "items_json": transactions[0]["items_json"],
            "total_amount": 1900.0,
            "paid_amount": 1900.0,
            "udharo_delta": 0.0,
            "balance_after": 0.0,
            "notes": "Paid in cash at counter.",
            "created_at": "2026-12-10T10:30:00Z",
        },
        {
            "customer_id": customer_ids["Ramesh Traders"],
            "transaction_id": tx_ids[1],
            "entry_type": "sale_paid",
            "items_json": transactions[1]["items_json"],
            "total_amount": 3600.0,
            "paid_amount": 3600.0,
            "udharo_delta": 0.0,
            "balance_after": 0.0,
            "notes": "Paid in full at pickup.",
            "created_at": "2026-12-11T11:00:00Z",
        },
        {
            "customer_id": customer_ids["Sita Kirana Store"],
            "transaction_id": tx_ids[2],
            "entry_type": "sale_udharo",
            "items_json": transactions[2]["items_json"],
            "total_amount": 1450.0,
            "paid_amount": 0.0,
            "udharo_delta": 1450.0,
            "balance_after": 1450.0,
            "notes": "Udharo balance due on cooking oil order.",
            "created_at": "2026-12-12T14:00:00Z",
        },
    ]

    conn.executemany(
        """
        INSERT INTO customer_ledger (
            customer_id, transaction_id, entry_type, items_json,
            total_amount, paid_amount, udharo_delta, balance_after,
            notes, created_at
        ) VALUES (
            :customer_id, :transaction_id, :entry_type, :items_json,
            :total_amount, :paid_amount, :udharo_delta, :balance_after,
            :notes, :created_at
        )
        """,
        ledger_entries,
    )

    # Active alerts: low-stock items + open credit balance alert.
    alerts: list[dict[str, Any]] = []
    for item in SEED_INVENTORY:
        if float(item["quantity"]) <= float(item["reorder_threshold"]):
            qty = int(item["quantity"]) if float(item["quantity"]).is_integer() else item["quantity"]
            threshold = (
                int(item["reorder_threshold"])
                if float(item["reorder_threshold"]).is_integer()
                else item["reorder_threshold"]
            )
            severity = "critical" if float(item["quantity"]) < float(item["reorder_threshold"]) else "warning"
            alerts.append(
                {
                    "severity": severity,
                    "alert_type": "low_stock",
                    "message": (
                        f"Low stock: {item['name']} has {qty} {item['unit']} remaining "
                        f"(reorder threshold: {threshold} {item['unit']})."
                    ),
                    "is_resolved": 0,
                    "created_at": "2026-12-15T10:00:00Z",
                }
            )

    alerts.append(
        {
            "severity": "warning",
            "alert_type": "udharo_overdue",
            "message": (
                "Unpaid Udharo balance: Sita Kirana Store owes Rs. 1,450 from December 12, 2026."
            ),
            "is_resolved": 0,
            "created_at": "2026-12-15T10:05:00Z",
        }
    )

    conn.executemany(
        """
        INSERT INTO alerts (severity, alert_type, message, is_resolved, created_at)
        VALUES (:severity, :alert_type, :message, :is_resolved, :created_at)
        """,
        alerts,
    )

    return {
        "inventory_items": len(SEED_INVENTORY),
        "customers": len(SEED_CUSTOMERS),
        "transactions": len(transactions),
        "alerts": len(alerts),
    }


def reset_and_seed_database(db_path: Path) -> dict[str, int]:
    """Wipe all tables, reset autoincrement counters, and seed deterministic demo data."""
    with db_session(db_path) as conn:
        init_schema(conn)
        for table in ALL_TABLES:
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM sqlite_sequence")
        return _insert_seed_data(conn)


def ensure_seeded_database(db_path: Path) -> bool:
    """Initialize schema and seed demo data only if the database is empty.

    Returns True if fresh seed data was inserted, False if data already existed.
    """
    with db_session(db_path) as conn:
        init_schema(conn)
        row = conn.execute("SELECT COUNT(*) AS count FROM inventory").fetchone()
        if row and int(row["count"]) > 0:
            return False
        _insert_seed_data(conn)
        return True

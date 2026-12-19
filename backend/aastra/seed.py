"""Deterministic Nepal factory demo seed data and idempotent reset."""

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
        "sku": "BEV-001",
        "name": "Frooti Mango Pack",
        "category": "Beverages",
        "quantity": 48.0,
        "unit": "packs",
        "reorder_threshold": 20.0,
        "unit_cost": 95.0,
        "selling_price": 120.0,
        "supplier_name": "Himalayan Beverage Distributors",
        "supplier_contact": "+977-9801122334",
        "updated_at": "2026-12-15T09:00:00Z",
    },
    {
        "sku": "BEV-002",
        "name": "Real Apple Juice 1L",
        "category": "Beverages",
        "quantity": 12.0,
        "unit": "packs",
        "reorder_threshold": 15.0,
        "unit_cost": 210.0,
        "selling_price": 260.0,
        "supplier_name": "Himalayan Beverage Distributors",
        "supplier_contact": "+977-9801122334",
        "updated_at": "2026-12-15T09:05:00Z",
    },
    {
        "sku": "BEV-003",
        "name": "Aquafina Water Case",
        "category": "Beverages",
        "quantity": 30.0,
        "unit": "cases",
        "reorder_threshold": 10.0,
        "unit_cost": 180.0,
        "selling_price": 220.0,
        "supplier_name": "Kathmandu Bottlers Pvt. Ltd.",
        "supplier_contact": "+977-9801223344",
        "updated_at": "2026-12-15T09:10:00Z",
    },
    {
        "sku": "SNK-001",
        "name": "Wai Wai Chicken Noodles Carton",
        "category": "Snacks & Noodles",
        "quantity": 8.0,
        "unit": "cartons",
        "reorder_threshold": 10.0,
        "unit_cost": 520.0,
        "selling_price": 600.0,
        "supplier_name": "CG Foods Wholesale Hub",
        "supplier_contact": "+977-9801334455",
        "updated_at": "2026-12-15T09:15:00Z",
    },
    {
        "sku": "SNK-002",
        "name": "Current Hot & Spicy Noodles Carton",
        "category": "Snacks & Noodles",
        "quantity": 22.0,
        "unit": "cartons",
        "reorder_threshold": 10.0,
        "unit_cost": 680.0,
        "selling_price": 780.0,
        "supplier_name": "Yashoda Foods Supply",
        "supplier_contact": "+977-9801445566",
        "updated_at": "2026-12-15T09:20:00Z",
    },
    {
        "sku": "SNK-003",
        "name": "Lays Classic Salted Box",
        "category": "Snacks & Noodles",
        "quantity": 15.0,
        "unit": "boxes",
        "reorder_threshold": 15.0,
        "unit_cost": 350.0,
        "selling_price": 420.0,
        "supplier_name": "Valley Snack Distributors",
        "supplier_contact": "+977-9801556677",
        "updated_at": "2026-12-15T09:25:00Z",
    },
    {
        "sku": "DRY-001",
        "name": "DDC Butter 500g",
        "category": "Dairy & Confectionery",
        "quantity": 25.0,
        "unit": "packs",
        "reorder_threshold": 10.0,
        "unit_cost": 460.0,
        "selling_price": 540.0,
        "supplier_name": "Lalitpur Dairy Depot",
        "supplier_contact": "+977-9801667788",
        "updated_at": "2026-12-15T09:30:00Z",
    },
    {
        "sku": "DRY-002",
        "name": "Dairy Milk Silk Display Box",
        "category": "Dairy & Confectionery",
        "quantity": 18.0,
        "unit": "boxes",
        "reorder_threshold": 8.0,
        "unit_cost": 950.0,
        "selling_price": 1150.0,
        "supplier_name": "Kathmandu Confectionery Co.",
        "supplier_contact": "+977-9801778899",
        "updated_at": "2026-12-15T09:35:00Z",
    },
    {
        "sku": "RAW-001",
        "name": "Refined Sugar Sack 50kg",
        "category": "Raw Materials & Packaging",
        "quantity": 4.0,
        "unit": "sacks",
        "reorder_threshold": 6.0,
        "unit_cost": 4800.0,
        "selling_price": 5200.0,
        "supplier_name": "Birgunj Agro Traders",
        "supplier_contact": "+977-9801889900",
        "updated_at": "2026-12-15T09:40:00Z",
    },
    {
        "sku": "RAW-002",
        "name": "Corrugated Shipping Cartons",
        "category": "Raw Materials & Packaging",
        "quantity": 120.0,
        "unit": "pieces",
        "reorder_threshold": 40.0,
        "unit_cost": 45.0,
        "selling_price": 60.0,
        "supplier_name": "Patan Packaging Works",
        "supplier_contact": "+977-9801990011",
        "updated_at": "2026-12-15T09:45:00Z",
    },
)

SEED_CUSTOMERS: tuple[dict[str, Any], ...] = (
    {
        "name": "Ramesh",
        "phone": "+977-9841001122",
        "address": "Kalimati, Kathmandu",
        "udharo_balance": 0.0,
        "total_purchases": 3600.0,
        "total_paid": 3600.0,
        "notes": "Regular beverage buyer from Kalimati wholesale market.",
        "created_at": "2026-12-01T08:00:00Z",
        "updated_at": "2026-12-10T10:30:00Z",
    },
    {
        "name": "Sita Kirana Store",
        "phone": "+977-9841223344",
        "address": "Baneshwor, Kathmandu",
        "udharo_balance": 4800.0,
        "total_purchases": 12000.0,
        "total_paid": 7200.0,
        "notes": "Pays in weekly installments.",
        "created_at": "2026-12-02T08:30:00Z",
        "updated_at": "2026-12-14T15:00:00Z",
    },
    {
        "name": "Himalayan Mart",
        "phone": "+977-9851334455",
        "address": "Jawalakhel, Lalitpur",
        "udharo_balance": 7800.0,
        "total_purchases": 7800.0,
        "total_paid": 0.0,
        "notes": "15-day credit terms on noodles and beverages.",
        "created_at": "2026-12-03T09:00:00Z",
        "updated_at": "2026-12-11T11:00:00Z",
    },
    {
        "name": "Pokhara Retail Mart",
        "phone": "+977-9856445566",
        "address": "Lakeside, Pokhara",
        "udharo_balance": 0.0,
        "total_purchases": 11500.0,
        "total_paid": 11500.0,
        "notes": "Always settles in full via bank transfer.",
        "created_at": "2026-12-04T09:30:00Z",
        "updated_at": "2026-12-13T16:15:00Z",
    },
)


def _insert_seed_data(conn: sqlite3.Connection) -> dict[str, int]:
    """Populate all tables with deterministic Nepal factory demo data."""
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
                total_paid, notes, created_at, updated_at
            ) VALUES (
                :name, :phone, :address, :udharo_balance, :total_purchases,
                :total_paid, :notes, :created_at, :updated_at
            )
            """,
            customer,
        )
        assert cursor.lastrowid is not None
        customer_ids[customer["name"]] = cursor.lastrowid

    # 10 transactions: 9 verified + 1 flagged supplier bill -> Silver tier (~72 Hygiene Score).
    transactions: list[dict[str, Any]] = [
        {
            "type": "sale",
            "vendor_or_customer": "Ramesh",
            "customer_id": customer_ids["Ramesh"],
            "payment_status": "paid",
            "paid_amount": 3600.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [{"name": "Frooti Mango Pack", "quantity": 30, "unit_price": 120.0, "total": 3600.0}]
            ),
            "subtotal": 3600.0,
            "tax": 0.0,
            "total_amount": 3600.0,
            "bill_number": "SAL-2026-001",
            "bill_date": "2026-12-10",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Cash sale verified.",
            "created_at": "2026-12-10T10:30:00Z",
        },
        {
            "type": "sale",
            "vendor_or_customer": "Sita Kirana Store",
            "customer_id": customer_ids["Sita Kirana Store"],
            "payment_status": "partial",
            "paid_amount": 4200.0,
            "udharo_amount": 7800.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Wai Wai Chicken Noodles Carton",
                        "quantity": 20,
                        "unit_price": 600.0,
                        "total": 12000.0,
                    }
                ]
            ),
            "subtotal": 12000.0,
            "tax": 0.0,
            "total_amount": 12000.0,
            "bill_number": "SAL-2026-002",
            "bill_date": "2026-12-10",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Partial payment recorded with remaining Udharo.",
            "created_at": "2026-12-10T14:00:00Z",
        },
        {
            "type": "customer_payment",
            "vendor_or_customer": "Sita Kirana Store",
            "customer_id": customer_ids["Sita Kirana Store"],
            "payment_status": "paid",
            "paid_amount": 3000.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps([]),
            "subtotal": 3000.0,
            "tax": 0.0,
            "total_amount": 3000.0,
            "bill_number": "PAY-2026-001",
            "bill_date": "2026-12-14",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Udharo installment received in cash.",
            "created_at": "2026-12-14T15:00:00Z",
        },
        {
            "type": "sale",
            "vendor_or_customer": "Himalayan Mart",
            "customer_id": customer_ids["Himalayan Mart"],
            "payment_status": "udharo",
            "paid_amount": 0.0,
            "udharo_amount": 7800.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Current Hot & Spicy Noodles Carton",
                        "quantity": 10,
                        "unit_price": 780.0,
                        "total": 7800.0,
                    }
                ]
            ),
            "subtotal": 7800.0,
            "tax": 0.0,
            "total_amount": 7800.0,
            "bill_number": "SAL-2026-003",
            "bill_date": "2026-12-11",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Credit sale recorded on Udharo.",
            "created_at": "2026-12-11T11:00:00Z",
        },
        {
            "type": "sale",
            "vendor_or_customer": "Pokhara Retail Mart",
            "customer_id": customer_ids["Pokhara Retail Mart"],
            "payment_status": "paid",
            "paid_amount": 11500.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Dairy Milk Silk Display Box",
                        "quantity": 10,
                        "unit_price": 1150.0,
                        "total": 11500.0,
                    }
                ]
            ),
            "subtotal": 11500.0,
            "tax": 0.0,
            "total_amount": 11500.0,
            "bill_number": "SAL-2026-004",
            "bill_date": "2026-12-13",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Settled via bank transfer.",
            "created_at": "2026-12-13T16:15:00Z",
        },
        {
            "type": "sale",
            "vendor_or_customer": "Kathmandu Walk-in Wholesale",
            "customer_id": None,
            "payment_status": "paid",
            "paid_amount": 22000.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Aquafina Water Case",
                        "quantity": 100,
                        "unit_price": 220.0,
                        "total": 22000.0,
                    }
                ]
            ),
            "subtotal": 22000.0,
            "tax": 0.0,
            "total_amount": 22000.0,
            "bill_number": "SAL-2026-005",
            "bill_date": "2026-12-14",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Counter wholesale cash sale.",
            "created_at": "2026-12-14T12:00:00Z",
        },
        {
            "type": "purchase",
            "vendor_or_customer": "CG Foods Wholesale Hub",
            "customer_id": None,
            "payment_status": "paid",
            "paid_amount": 10400.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Wai Wai Chicken Noodles Carton",
                        "quantity": 20,
                        "unit_price": 520.0,
                        "total": 10400.0,
                    }
                ]
            ),
            "subtotal": 10400.0,
            "tax": 0.0,
            "total_amount": 10400.0,
            "bill_number": "BILL-CG-2026-019",
            "bill_date": "2026-12-08",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Supplier bill math verified.",
            "created_at": "2026-12-08T11:30:00Z",
        },
        {
            "type": "purchase",
            "vendor_or_customer": "Birgunj Agro Traders",
            "customer_id": None,
            "payment_status": "paid",
            "paid_amount": 14400.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Refined Sugar Sack 50kg",
                        "quantity": 3,
                        "unit_price": 4800.0,
                        "total": 14400.0,
                    }
                ]
            ),
            "subtotal": 14400.0,
            "tax": 0.0,
            "total_amount": 14400.0,
            "bill_number": "BILL-BAT-2026-008",
            "bill_date": "2026-12-09",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Supplier bill math verified.",
            "created_at": "2026-12-09T13:20:00Z",
        },
        {
            "type": "expense",
            "vendor_or_customer": "NEA Electricity & Local Delivery",
            "customer_id": None,
            "payment_status": "paid",
            "paid_amount": 4500.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [{"name": "Factory Power & Delivery Fuel", "quantity": 1, "unit_price": 4500.0, "total": 4500.0}]
            ),
            "subtotal": 4500.0,
            "tax": 0.0,
            "total_amount": 4500.0,
            "bill_number": "EXP-2026-012",
            "bill_date": "2026-12-12",
            "bill_image_path": None,
            "audit_status": "verified",
            "audit_notes": "Monthly utility and dispatch expense.",
            "created_at": "2026-12-12T17:00:00Z",
        },
        {
            "type": "purchase",
            "vendor_or_customer": "Himalayan Beverage Distributors",
            "customer_id": None,
            "payment_status": "paid",
            "paid_amount": 12500.0,
            "udharo_amount": 0.0,
            "items_json": json.dumps(
                [
                    {
                        "name": "Frooti Mango Pack",
                        "quantity": 120,
                        "unit_price": 95.0,
                        "total": 11400.0,
                    }
                ]
            ),
            "subtotal": 11400.0,
            "tax": 0.0,
            "total_amount": 12500.0,
            "bill_number": "BILL-HBD-2026-041",
            "bill_date": "2026-12-14",
            "bill_image_path": None,
            "audit_status": "flagged",
            "audit_notes": (
                "Printed total (Rs. 12,500) exceeds computed line items + tax "
                "(Rs. 11,400) by Rs. 1,100."
            ),
            "created_at": "2026-12-14T18:00:00Z",
        },
    ]

    tx_ids: list[int] = []
    for tx in transactions:
        cursor = conn.execute(
            """
            INSERT INTO transactions (
                type, vendor_or_customer, customer_id, payment_status,
                paid_amount, udharo_amount, items_json, subtotal, tax,
                total_amount, bill_number, bill_date, bill_image_path,
                audit_status, audit_notes, created_at
            ) VALUES (
                :type, :vendor_or_customer, :customer_id, :payment_status,
                :paid_amount, :udharo_amount, :items_json, :subtotal, :tax,
                :total_amount, :bill_number, :bill_date, :bill_image_path,
                :audit_status, :audit_notes, :created_at
            )
            """,
            tx,
        )
        assert cursor.lastrowid is not None
        tx_ids.append(cursor.lastrowid)

    # Customer ledger entries matching each customer's transactions and running Udharo balance.
    ledger_entries: list[dict[str, Any]] = [
        {
            "customer_id": customer_ids["Ramesh"],
            "transaction_id": tx_ids[0],
            "entry_type": "sale_paid",
            "items_json": transactions[0]["items_json"],
            "total_amount": 3600.0,
            "paid_amount": 3600.0,
            "udharo_delta": 0.0,
            "balance_after": 0.0,
            "notes": "Paid in full at pickup.",
            "created_at": "2026-12-10T10:30:00Z",
        },
        {
            "customer_id": customer_ids["Sita Kirana Store"],
            "transaction_id": tx_ids[1],
            "entry_type": "sale_partial",
            "items_json": transactions[1]["items_json"],
            "total_amount": 12000.0,
            "paid_amount": 4200.0,
            "udharo_delta": 7800.0,
            "balance_after": 7800.0,
            "notes": "Paid Rs. 4,200 upfront; Rs. 7,800 on Udharo.",
            "created_at": "2026-12-10T14:00:00Z",
        },
        {
            "customer_id": customer_ids["Sita Kirana Store"],
            "transaction_id": tx_ids[2],
            "entry_type": "payment",
            "items_json": json.dumps([]),
            "total_amount": 3000.0,
            "paid_amount": 3000.0,
            "udharo_delta": -3000.0,
            "balance_after": 4800.0,
            "notes": "Cash Udharo installment.",
            "created_at": "2026-12-14T15:00:00Z",
        },
        {
            "customer_id": customer_ids["Himalayan Mart"],
            "transaction_id": tx_ids[3],
            "entry_type": "sale_udharo",
            "items_json": transactions[3]["items_json"],
            "total_amount": 7800.0,
            "paid_amount": 0.0,
            "udharo_delta": 7800.0,
            "balance_after": 7800.0,
            "notes": "Full order taken on Udharo.",
            "created_at": "2026-12-11T11:00:00Z",
        },
        {
            "customer_id": customer_ids["Pokhara Retail Mart"],
            "transaction_id": tx_ids[4],
            "entry_type": "sale_paid",
            "items_json": transactions[4]["items_json"],
            "total_amount": 11500.0,
            "paid_amount": 11500.0,
            "udharo_delta": 0.0,
            "balance_after": 0.0,
            "notes": "Paid via bank transfer.",
            "created_at": "2026-12-13T16:15:00Z",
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

    # Active alerts: low-stock items + 1 unresolved bill discrepancy (Silver tier start) + overdue Udharo.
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
            "severity": "critical",
            "alert_type": "bill_discrepancy",
            "message": (
                "Unresolved bill discrepancy on BILL-HBD-2026-041 from Himalayan Beverage "
                "Distributors: printed total Rs. 12,500 differs from computed Rs. 11,400 by Rs. 1,100."
            ),
            "is_resolved": 0,
            "created_at": "2026-12-14T18:05:00Z",
        }
    )
    alerts.append(
        {
            "severity": "warning",
            "alert_type": "udharo_overdue",
            "message": (
                "Unpaid Udharo balance: Himalayan Mart owes Rs. 7,800 from December 11, 2026."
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

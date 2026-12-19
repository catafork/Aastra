"""End-to-end HTTP tests for Ticket 03: Unified SQLite Parties, Favourites & Customer Space."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from aastra.config import Settings
from aastra.main import create_app


def test_sqlite_party_crud_and_additive_migration(tmp_path: Path) -> None:
    """Legacy SQLite DBs migrate safely and store party_type, is_favorite, and email in SQLite."""
    db_path = tmp_path / "legacy_parties.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            phone TEXT NOT NULL,
            address TEXT NOT NULL,
            udharo_balance REAL NOT NULL DEFAULT 0.0,
            total_purchases REAL NOT NULL DEFAULT 0.0,
            total_paid REAL NOT NULL DEFAULT 0.0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO customers (
            name, phone, address, udharo_balance, total_purchases,
            total_paid, notes, created_at, updated_at
        ) VALUES (
            'Legacy Buyer', '9841999999', 'Patan', 500.0, 500.0,
            0.0, 'Old record', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'
        );
        """
    )
    conn.commit()
    conn.close()

    settings = Settings(llm_provider="mock", aastra_db_path=str(db_path))
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        listed = client.get("/api/customers")
        assert listed.status_code == 200
        legacy = next(c for c in listed.json()["customers"] if c["name"] == "Legacy Buyer")
        assert legacy["party_type"] == "customer"
        assert legacy["is_favorite"] is False
        assert legacy["email"] == ""

        # Create a favourite retailer with email and address solely in SQLite.
        created = client.post(
            "/api/customers",
            json={
                "name": "Everest Wholesale",
                "phone": "+977-9851002233",
                "email": "orders@everest.np",
                "address": "Kalanki, Kathmandu",
                "notes": "Main beverage distributor",
                "party_type": "retailer",
                "is_favorite": True,
            },
        )
        assert created.status_code == 201
        retailer = created.json()
        assert retailer["party_type"] == "retailer"
        assert retailer["is_favorite"] is True
        assert retailer["email"] == "orders@everest.np"
        assert retailer["address"] == "Kalanki, Kathmandu"

        # Toggle favourite off and update email/party_type via PATCH.
        toggled = client.patch(
            f"/api/customers/{retailer['id']}",
            json={"is_favorite": False, "email": "sales@everest.np"},
        )
        assert toggled.status_code == 200
        assert toggled.json()["is_favorite"] is False
        assert toggled.json()["email"] == "sales@everest.np"
        assert toggled.json()["party_type"] == "retailer"


def test_rename_party_preserves_favourite_history_and_balance_and_blocks_duplicates(
    client: TestClient,
) -> None:
    """Renaming a party keeps is_favorite, ledger history, and balance due with zero orphans."""
    before_customers = client.get("/api/customers").json()["customers"]
    sita = next(c for c in before_customers if c["name"] == "Sita Kirana Store")

    # Star Sita first
    starred = client.patch(f"/api/customers/{sita['id']}", json={"is_favorite": True})
    assert starred.status_code == 200
    assert starred.json()["is_favorite"] is True

    # Rename Sita -> Sita Supermart
    renamed = client.patch(
        f"/api/customers/{sita['id']}",
        json={"name": "Sita Supermart", "email": "sita@supermart.np"},
    )
    assert renamed.status_code == 200
    renamed_body = renamed.json()
    assert renamed_body["id"] == sita["id"]
    assert renamed_body["name"] == "Sita Supermart"
    assert renamed_body["is_favorite"] is True
    assert renamed_body["udharo_balance"] == 1450.0
    assert renamed_body["email"] == "sita@supermart.np"

    # Zero duplicate or orphaned rows; transactions reflect renamed party.
    after_customers = client.get("/api/customers").json()["customers"]
    assert len(after_customers) == len(before_customers)
    assert all(c["name"] != "Sita Kirana Store" for c in after_customers)
    assert any(c["name"] == "Sita Supermart" and c["is_favorite"] for c in after_customers)

    detail = client.get(f"/api/customers/{sita['id']}").json()
    assert detail["customer"]["name"] == "Sita Supermart"
    assert detail["customer"]["is_favorite"] is True
    assert len(detail["purchase_history"]) == 1
    assert detail["customer"]["udharo_balance"] == 1450.0

    txs = client.get("/api/transactions").json()["transactions"]
    assert any(
        tx["customer_id"] == sita["id"] and tx["vendor_or_customer"] == "Sita Supermart"
        for tx in txs
    )

    # Renaming to an existing party's name (case-insensitive) returns 409 Conflict.
    dup = client.patch(f"/api/customers/{sita['id']}", json={"name": "nitin sharma"})
    assert dup.status_code == 409

    # Upserting via POST /api/customers without party_type/is_favorite preserves existing flags.
    ramesh = next(c for c in after_customers if c["name"] == "Ramesh Traders")
    assert ramesh["party_type"] == "retailer"
    assert ramesh["is_favorite"] is True
    upsert = client.post(
        "/api/customers",
        json={"name": "Ramesh Traders", "notes": "Updated note only"},
    )
    assert upsert.status_code == 201
    assert upsert.json()["party_type"] == "retailer"
    assert upsert.json()["is_favorite"] is True

    # Renaming a retailer also updates non-customer_id transactions (e.g. purchases/returns).
    purchase_tx = client.post(
        "/api/transactions",
        json={
            "type": "purchase",
            "vendor_or_customer": "Ramesh Traders",
            "description": "Wholesale restock",
            "amount": 500.0,
            "category_label": "Purchase",
            "source": "Manual",
        },
    )
    assert purchase_tx.status_code == 201
    ramesh_renamed = client.patch(
        f"/api/customers/{ramesh['id']}",
        json={"name": "Ramesh Wholesale Hub"},
    )
    assert ramesh_renamed.status_code == 200
    all_txs = client.get("/api/transactions").json()["transactions"]
    assert any(
        tx["id"] == purchase_tx.json()["id"]
        and tx["vendor_or_customer"] == "Ramesh Wholesale Hub"
        for tx in all_txs
    )


def test_customer_space_detail_returns_totals_order_count_and_true_item_units(
    client: TestClient,
) -> None:
    """GET /api/customers/{id} returns totals, order_count, and true product units in history."""
    customers = client.get("/api/customers").json()["customers"]
    nitin = next(c for c in customers if c["name"] == "Nitin Sharma")

    detail = client.get(f"/api/customers/{nitin['id']}").json()
    assert detail["total_bought"] == 1900.0
    assert detail["total_paid"] == 1900.0
    assert detail["balance_due"] == 0.0
    assert detail["order_count"] == 1
    assert detail["customer"]["is_favorite"] is True
    assert detail["customer"]["party_type"] == "customer"

    items = detail["purchase_history"][0]["items"]
    by_item = {item["name"]: item for item in items}
    assert by_item["Biscuits"]["unit"] == "packet"
    assert by_item["Biscuits"]["quantity"] == 20.0
    assert by_item["Whole Milk"]["unit"] == "Gallon"
    assert by_item["Whole Milk"]["quantity"] == 4.0


def test_inline_payment_and_sale_inside_customer_space_update_sqlite_atomically(
    client: TestClient,
) -> None:
    """Inline Customer Space payment reduces balance due & resolves alert; inline sale updates stock & totals."""
    customers = client.get("/api/customers").json()["customers"]
    sita = next(c for c in customers if c["name"] == "Sita Kirana Store")

    # Overpayment is rejected cleanly with 409 Conflict.
    overpay = client.post(
        f"/api/customers/{sita['id']}/payments",
        json={"amount": 2000.0, "notes": "Too much"},
    )
    assert overpay.status_code == 409

    # Partial payment of Rs. 450 reduces balance due from 1,450 -> 1,000.
    partial_pay = client.post(
        f"/api/customers/{sita['id']}/payments",
        json={"amount": 450.0, "notes": "Cash installment"},
    )
    assert partial_pay.status_code == 201
    after_partial = partial_pay.json()
    assert after_partial["hud_state"] == "success"
    assert "450 rupees" in after_partial["tts_text"].lower()
    assert after_partial["balance_due"] == 1000.0
    assert after_partial["total_paid"] == 450.0
    assert len(after_partial["payment_history"]) == 1
    assert after_partial["payment_history"][0]["paid_amount"] == 450.0

    # Remaining Rs. 1,000 clears balance due and resolves Sita's overdue alert.
    full_pay = client.post(
        f"/api/customers/{sita['id']}/payments",
        json={"amount": 1000.0, "notes": "Final settlement"},
    )
    assert full_pay.status_code == 201
    after_full = full_pay.json()
    assert after_full["balance_due"] == 0.0
    assert after_full["total_paid"] == 1450.0
    assert len(after_full["payment_history"]) == 2
    alerts = client.get("/api/alerts").json()["alerts"]
    assert all("Sita Kirana Store" not in a["message"] for a in alerts)

    # Paying again when balance due is 0 returns 409 Conflict.
    zero_pay = client.post(f"/api/customers/{sita['id']}/payments", json={"amount": 100.0})
    assert zero_pay.status_code == 409

    # Inline Log Sale for Sita using Whole Milk (Gallon) updates stock, order_count, and itemized history.
    inv_items = [
        item
        for group in client.get("/api/inventory").json()["categories"]
        for item in group["items"]
    ]
    milk = next(item for item in inv_items if item["name"] == "Whole Milk")
    sale_res = client.post(
        "/api/transactions",
        json={
            "type": "sale",
            "vendor_or_customer": sita["name"],
            "description": "Whole Milk",
            "inventory_id": milk["id"],
            "quantity": 2,
            "amount": 700.0,
            "payment_status": "paid",
            "category_label": "Sale",
            "source": "Manual",
        },
    )
    assert sale_res.status_code == 201

    detail_after_sale = client.get(f"/api/customers/{sita['id']}").json()
    assert detail_after_sale["order_count"] == 2
    assert detail_after_sale["total_bought"] == 2150.0
    assert detail_after_sale["total_paid"] == 2150.0
    assert detail_after_sale["balance_due"] == 0.0
    latest_order = detail_after_sale["purchase_history"][0]
    assert latest_order["items"][0]["name"] == "Whole Milk"
    assert latest_order["items"][0]["unit"] == "Gallon"
    assert latest_order["items"][0]["quantity"] == 2.0

    inv_after = [
        item
        for group in client.get("/api/inventory").json()["categories"]
        for item in group["items"]
    ]
    milk_after = next(item for item in inv_after if item["name"] == "Whole Milk")
    assert milk_after["quantity"] == 22.0




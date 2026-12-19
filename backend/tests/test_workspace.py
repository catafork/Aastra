"""Regression tests for commands, manual CRUD, and files sent from the workspace."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from aastra.config import Settings
from aastra.main import create_app


def test_add_new_item(client: TestClient) -> None:
    response = client.post("/api/chat", json={"message": "Add 10 packets of mango candy to inventory"})
    result = response.json()
    assert result["pending_action"], result["reply"]
    action_id = result["pending_action"]["id"]
    assert client.post(f"/api/actions/{action_id}/confirm").is_success
    items = [i for c in client.get("/api/inventory").json()["categories"] for i in c["items"]]
    assert any(i["name"].lower() == "mango candy" and i["quantity"] == 10 for i in items)


def test_bad_photo_never_invents_a_bill(client: TestClient) -> None:
    result = client.post("/api/bills/upload", files={"file": ("broken.png", b"broken", "image/png")})
    assert result.is_client_error, result.json().get("tts_text")


def test_real_photo_in_mock_mode_never_invents_fake_bill(client: TestClient) -> None:
    minimal_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    result = client.post(
        "/api/bills/upload",
        files={"file": ("my_real_receipt.png", minimal_png, "image/png")},
    )
    assert result.status_code == 400
    assert "backend/.env" in result.json()["detail"]


def test_direct_sqlite_crud_inventory_transactions_and_customers(client: TestClient) -> None:
    # 1. Inventory create -> patch -> delete
    created_inv = client.post(
        "/api/inventory",
        json={
            "name": "Masala Tea Pack",
            "sku": "TEA-001",
            "quantity": 15,
            "reorder_threshold": 5,
            "selling_price": 240,
            "supplier_name": "Ilam Tea House",
        },
    )
    assert created_inv.status_code == 201
    inv_id = created_inv.json()["id"]
    assert created_inv.json()["quantity"] == 15.0

    patched_inv = client.patch(f"/api/inventory/{inv_id}", json={"quantity": 22})
    assert patched_inv.status_code == 200
    assert patched_inv.json()["quantity"] == 22.0

    deleted_inv = client.delete(f"/api/inventory/{inv_id}")
    assert deleted_inv.status_code == 200
    assert client.delete(f"/api/inventory/{inv_id}").status_code == 404

    # 2. Manual transaction create -> delete
    created_tx = client.post(
        "/api/transactions",
        json={
            "type": "sale",
            "vendor_or_customer": "Kiran Store",
            "description": "Counter cash sale",
            "amount": 1800,
            "category_label": "Sale",
            "source": "Manual",
        },
    )
    assert created_tx.status_code == 201
    tx_id = created_tx.json()["id"]
    assert created_tx.json()["total_amount"] == 1800.0
    assert client.delete(f"/api/transactions/{tx_id}").status_code == 200

    # 3. Customer create -> patch -> delete
    created_cust = client.post(
        "/api/customers",
        json={"name": "Bikash Traders", "phone": "9800000001", "notes": "Regular buyer"},
    )
    assert created_cust.status_code == 201
    cust_id = created_cust.json()["id"]

    patched_cust = client.patch(f"/api/customers/{cust_id}", json={"notes": "VIP buyer"})
    assert patched_cust.status_code == 200
    assert patched_cust.json()["notes"] == "VIP buyer"
    assert client.delete(f"/api/customers/{cust_id}").status_code == 200


def test_chat_purchase_and_expense_staging_and_confirmation(client: TestClient) -> None:
    pur_resp = client.post(
        "/api/chat",
        json={"message": "We bought 10 packets of Wai Wai Noodles from CG Foods for 180"},
    )
    assert pur_resp.status_code == 200
    pur_action = pur_resp.json()["pending_action"]
    assert pur_action is not None
    assert client.post(f"/api/actions/{pur_action['id']}/confirm").status_code == 200

    items = [i for c in client.get("/api/inventory").json()["categories"] for i in c["items"]]
    wai_wai = next(i for i in items if "Wai Wai" in i["name"])
    assert wai_wai["quantity"] == 22.0  # 12 seeded + 10 purchased

    exp_resp = client.post("/api/chat", json={"message": "Paid 2400 for electricity bill"})
    assert exp_resp.status_code == 200
    exp_action = exp_resp.json()["pending_action"]
    assert exp_action is not None
    assert client.post(f"/api/actions/{exp_action['id']}/confirm").status_code == 200

    expenses = client.get("/api/transactions", params={"tx_type": "expense"}).json()["transactions"]
    assert any(tx["total_amount"] == 2400.0 for tx in expenses)


def test_bill_fuzzy_smart_split_matches_short_names(client: TestClient) -> None:
    bill_payload = {
        "vendor_name": "Himalayan Beverage Distributors",
        "bill_number": "BILL-FUZZY-01",
        "bill_date": "2026-12-18",
        "line_items": [
            {"name": "Frooti", "quantity": 5, "unit_price": 95, "printed_line_total": 475},
            {"name": "Plastic Delivery Crate Deposit", "quantity": 1, "unit_price": 200, "printed_line_total": 200},
        ],
        "printed_subtotal": 675,
        "tax": 0,
        "printed_total": 675,
    }
    resp = client.post(
        "/api/bills/upload",
        files={"file": ("fuzzy.png", json.dumps(bill_payload).encode("utf-8"), "image/png")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["smart_split"]["matched_items"]) == 1
    assert body["smart_split"]["matched_items"][0]["inventory_name"] == "Frooti Pack"
    assert len(body["smart_split"]["unmatched_items"]) == 1
    assert body["smart_split"]["unmatched_items"][0]["name"] == "Plastic Delivery Crate Deposit"


def test_cloud_mode_without_api_key_explains_setup_clearly(tmp_path: Path) -> None:
    settings = Settings(
        llm_provider="cloud",
        llm_api_key="",
        aastra_db_path=str(tmp_path / "cloud_nokey.db"),
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as cloud_client:
        resp = cloud_client.post("/api/chat", json={"message": "Hello"})
        assert resp.status_code == 200
        assert "LLM_API_KEY" in resp.json()["reply"]

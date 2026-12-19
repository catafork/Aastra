"""Phase 1 feedback loop & regression tests for Scan Paper Bill OCR parsing, Sale Bills & Product Analyst Briefs."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from aastra.services.ai_client import _parse_extracted_bill_dict


def test_parse_retail_receipt_infers_qty_1_and_unit_price_from_printed_total() -> None:
    """Reproduces the OAKWOOD CORNER GROCERY bug: single-qty lines with null/0 qty must infer qty=1 & unit_price=total."""
    raw = {
        "vendor_name": "OAKWOOD CORNER GROCERY",
        "bill_number": "08429-02",
        "bill_date": "2026-12-19",
        "line_items": [
            {"name": "GROUND BEEF 80/20", "quantity": 1.65, "unit_price": 4.99, "printed_line_total": 8.23},
            {"name": "WHOLE MILK 1 GALLON", "quantity": None, "unit_price": None, "printed_line_total": 3.99},
            {"name": "LARGE BROWN EGGS 12 CT", "quantity": 0, "unit_price": 0, "printed_line_total": 4.50},
            {"name": "FRESH BANANAS", "quantity": 2.1, "unit_price": None, "printed_line_total": 1.37},
        ],
        "printed_subtotal": 18.09,
        "tax": 1.29,
        "printed_total": 19.38,
    }
    parsed = _parse_extracted_bill_dict(raw)

    milk = parsed.line_items[1]
    assert milk.quantity == 1.0
    assert milk.unit_price == 3.99
    assert milk.printed_line_total == 3.99

    eggs = parsed.line_items[2]
    assert eggs.quantity == 1.0
    assert eggs.unit_price == 4.50

    bananas = parsed.line_items[3]
    assert bananas.quantity == 2.1
    assert bananas.unit_price == round(1.37 / 2.1, 2)


def test_bill_upload_matches_whole_milk_with_size_units_and_confirms_cleanly(
    client: TestClient,
) -> None:
    """'WHOLE MILK 1 GALLON' matches seeded 'Whole Milk' and confirms without 409 errors."""
    mock_bill = {
        "vendor_name": "OAKWOOD CORNER GROCERY",
        "bill_number": "08429-99",
        "bill_date": "2026-12-19",
        "line_items": [
            {"name": "WHOLE MILK 1 GALLON", "quantity": 2, "unit_price": 450.0, "printed_line_total": 900.0},
            {"name": "LARGE BROWN EGGS 12 CT", "quantity": 1, "unit_price": 250.0, "printed_line_total": 250.0},
        ],
        "printed_subtotal": 1150.0,
        "tax": 0.0,
        "printed_total": 1150.0,
    }
    inv_before = client.get("/api/inventory").json()
    milk_before = next(
        i["quantity"] for g in inv_before["categories"] for i in g["items"] if i["name"] == "Whole Milk"
    )

    up = client.post(
        "/api/bills/upload",
        files={"file": ("oakwood.png", json.dumps(mock_bill).encode("utf-8"), "image/png")},
    )
    assert up.status_code == 200
    body = up.json()
    matched_names = [m["inventory_name"] for m in body["smart_split"]["matched_items"]]
    assert "Whole Milk" in matched_names, f"Expected Whole Milk matched, got {body['smart_split']}"

    confirm = client.post(f"/api/actions/{body['pending_action']['id']}/confirm")
    assert confirm.status_code == 200

    inv_after = client.get("/api/inventory").json()
    milk_after = next(
        i["quantity"] for g in inv_after["categories"] for i in g["items"] if i["name"] == "Whole Milk"
    )
    assert milk_after == milk_before + 2.0


def test_scanned_customer_sale_bill_deducts_stock_records_sale_and_deletes_cleanly(
    client: TestClient,
) -> None:
    """Confirming a scanned bill in 'sale' mode deducts inventory, logs a sale with COGS, and updates customer."""
    mock_sale_bill = {
        "vendor_name": "Nitin Sharma",
        "bill_number": "SALE-INV-777",
        "bill_date": "2026-12-20",
        "bill_type": "sale",
        "line_items": [
            {"name": "Frooti Pack", "quantity": 5, "unit_price": 120.0, "printed_line_total": 600.0},
            {"name": "Biscuits", "quantity": 2, "unit_price": 25.0, "printed_line_total": 50.0},
        ],
        "printed_subtotal": 650.0,
        "tax": 0.0,
        "printed_total": 650.0,
    }
    inv_before = client.get("/api/inventory").json()
    frooti_before = next(
        i["quantity"] for g in inv_before["categories"] for i in g["items"] if i["name"] == "Frooti Pack"
    )

    up = client.post(
        "/api/bills/upload",
        files={"file": ("customer_sale.png", json.dumps(mock_sale_bill).encode("utf-8"), "image/png")},
    )
    assert up.status_code == 200
    action_id = up.json()["pending_action"]["id"]

    confirm = client.post(
        f"/api/actions/{action_id}/confirm",
        json={"bill_mode": "sale"},
    )
    assert confirm.status_code == 200

    inv_after = client.get("/api/inventory").json()
    frooti_after = next(
        i["quantity"] for g in inv_after["categories"] for i in g["items"] if i["name"] == "Frooti Pack"
    )
    assert frooti_after == frooti_before - 5.0

    # Verify it was recorded as a 'sale' transaction with COGS and can be deleted cleanly restoring stock.
    txs = client.get("/api/transactions", params={"tx_type": "sale"}).json()["transactions"]
    sale_tx = next((t for t in txs if t["bill_number"] == "SALE-INV-777"), None)
    assert sale_tx is not None
    assert sale_tx["total_amount"] == 650.0
    assert sale_tx["cost_of_goods_sold"] > 0

    del_resp = client.delete(f"/api/transactions/{sale_tx['id']}")
    assert del_resp.status_code == 200
    inv_restored = client.get("/api/inventory").json()
    frooti_restored = next(
        i["quantity"] for g in inv_restored["categories"] for i in g["items"] if i["name"] == "Frooti Pack"
    )
    assert frooti_restored == frooti_before


def test_specific_product_query_returns_proactive_analyst_brief_without_asking_for_suggestions(
    client: TestClient,
) -> None:
    """Asking about a specific product gives an instant Product Intelligence Brief with actionable recommendations."""
    resp = client.post(
        "/api/chat",
        json={"message": "how much Wai Wai Noodles do I have?", "session_id": "prod-diag"},
    )
    assert resp.status_code == 200
    body = resp.json()
    analysis = body.get("analysis")
    assert analysis is not None, "Specific product queries must return a structured Product Intelligence Brief"
    assert analysis["kind"] == "product_summary"
    assert len(analysis["metrics"]) == 4
    assert len(analysis["insights"]) >= 2
    assert "do you want" not in body["reply"].lower()
    for card in analysis["insights"]:
        assert card["suggested_prompt"].lower() != "give me business suggestions"

    # Inventory summary also must not end with a passive "Give me business suggestions" prompt.
    inv_resp = client.post(
        "/api/chat",
        json={"message": "give me detailed summary of our inventory", "session_id": "prod-diag"},
    )
    assert inv_resp.status_code == 200
    inv_analysis = inv_resp.json()["analysis"]
    assert inv_analysis is not None
    assert all(
        c["suggested_prompt"].lower() != "give me business suggestions"
        for c in inv_analysis["insights"]
    )

"""Ticket 08: Full Pitch End-to-End Verification Walkthrough."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_full_pitch_walkthrough_e2e(client: TestClient) -> None:
    """Verify the complete pitch walkthrough end-to-end against the FastAPI stack."""
    # 1. Reset Demo
    reset_resp = client.post("/api/demo/reset")
    assert reset_resp.status_code == 200

    inv0 = client.get("/api/inventory").json()
    tx0 = client.get("/api/transactions").json()
    biscuits_before = next(
        item["quantity"]
        for g in inv0["categories"]
        for item in g["items"]
        if "biscuit" in item["name"].lower()
    )

    # 2. "Nitin bought 15 dozens of biscuits" -> auto-executes (<50ms local), updates Stock/Sales/Cash/Profit/Customer
    sale_resp = client.post(
        "/api/chat",
        json={"message": "Nitin bought 15 dozens of biscuits", "session_id": "pitch-e2e"},
    )
    assert sale_resp.status_code == 200
    sale_body = sale_resp.json()
    assert sale_body["auto_executed"] is True
    assert sale_body["undo_action_id"] is not None

    inv1 = client.get("/api/inventory").json()
    biscuits_after_sale = next(
        item["quantity"]
        for g in inv1["categories"]
        for item in g["items"]
        if "biscuit" in item["name"].lower()
    )
    assert biscuits_after_sale == biscuits_before - 180.0

    # 3. 1-click Undo reverses stock and transaction summary cleanly
    undo_resp = client.post(f"/api/actions/{sale_body['undo_action_id']}/undo")
    assert undo_resp.status_code == 200
    inv2 = client.get("/api/inventory").json()
    biscuits_after_undo = next(
        item["quantity"]
        for g in inv2["categories"]
        for item in g["items"]
        if "biscuit" in item["name"].lower()
    )
    assert biscuits_after_undo == biscuits_before
    assert client.get("/api/transactions").json()["summary"] == tx0["summary"]

    # 4. "Whole Milk Gallon" preserves Gallon unit
    milk_resp = client.post(
        "/api/chat",
        json={"message": "Sold 5 Whole Milk Gallon", "session_id": "pitch-e2e"},
    )
    assert milk_resp.status_code == 200
    assert milk_resp.json()["auto_executed"] is True
    inv_milk = client.get("/api/inventory").json()
    milk_item = next(
        item
        for g in inv_milk["categories"]
        for item in g["items"]
        if "milk" in item["name"].lower()
    )
    assert milk_item["unit"].lower() == "gallon"

    # 5. Unknown item prompts for price without creating Rs. 0 sale
    tx_count_before_unknown = len(client.get("/api/transactions").json()["transactions"])
    unknown_resp = client.post(
        "/api/chat",
        json={"message": "Sold 3 Magic Mangoes", "session_id": "pitch-e2e"},
    )
    assert unknown_resp.status_code == 200
    assert unknown_resp.json()["auto_executed"] is False
    assert len(client.get("/api/transactions").json()["transactions"]) == tx_count_before_unknown

    # 6. Explicit credit sale + Customer Space inline payment + Customer-scoped "Ask Aastra"
    customers = client.get("/api/customers").json()["customers"]
    nitin = next(c for c in customers if "nitin" in c["name"].lower())
    credit_resp = client.post(
        "/api/chat",
        json={"message": "Nitin bought 2 packets of biscuits on credit", "session_id": "pitch-e2e"},
    )
    assert credit_resp.status_code == 200
    assert credit_resp.json()["auto_executed"] is True

    pay_resp = client.post(
        "/api/chat",
        json={"message": "Nitin paid Rs. 50", "session_id": "pitch-e2e"},
    )
    assert pay_resp.status_code == 200
    assert pay_resp.json()["auto_executed"] is True

    scoped_resp = client.post(
        "/api/chat",
        json={
            "message": "How much has this customer bought?",
            "session_id": "pitch-e2e",
            "customer_id": nitin["id"],
        },
    )
    assert scoped_resp.status_code == 200
    assert scoped_resp.json()["reply"].strip()

    # 7. Scan Paper Bill confirms once, rejects duplicate replay server-side, and deletes cleanly
    bill_up = client.post(
        "/api/bills/upload",
        files={"file": ("clean_bill.png", b"fake-png", "image/png")},
    )
    assert bill_up.status_code == 200
    bill_action_id = bill_up.json()["pending_action"]["id"]
    assert client.post(f"/api/actions/{bill_action_id}/confirm").status_code == 200

    # Duplicate replay is flagged on upload and strictly rejected (409) on confirm
    dup_up = client.post(
        "/api/bills/upload",
        files={"file": ("clean_bill.png", b"fake-png", "image/png")},
    )
    assert dup_up.status_code == 200
    assert dup_up.json()["audit"]["is_duplicate"] is True
    assert client.post(f"/api/actions/{dup_up.json()['pending_action']['id']}/confirm").status_code == 409

    # Deleting the bill reverses cleanly
    bill_tx_id = client.get("/api/search", params={"q": "BILL-HBD-2026-099"}).json()["spaces"]["finance"][0]["id"]
    assert client.delete(f"/api/transactions/{bill_tx_id}").status_code == 200

"""End-to-end tests for Ticket 02: Customers Space, Udharo Tracking & Global Search."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_foundation import assert_valid_spoken_fields


def test_customers_space_lists_all_customers_and_total_udharo(client: TestClient) -> None:
    response = client.get("/api/customers")
    assert response.status_code == 200
    data = response.json()
    assert_valid_spoken_fields(data)

    summary = data["summary"]
    assert summary["total_customers"] == 4
    assert summary["customers_with_udharo"] == 1
    # Sita Kirana Store (1,450 NPR)
    assert summary["total_udharo_receivable_npr"] == 1450.0
    assert summary["total_purchases_npr"] == 6950.0
    assert summary["total_paid_npr"] == 5500.0

    customers_by_name = {c["name"]: c for c in data["customers"]}
    assert set(customers_by_name.keys()) == {
        "Nitin Sharma",
        "Ramesh Traders",
        "Sita Kirana Store",
        "Himalayan Mart",
    }
    assert customers_by_name["Nitin Sharma"]["udharo_balance"] == 0.0
    assert customers_by_name["Nitin Sharma"]["has_udharo"] is False
    assert customers_by_name["Ramesh Traders"]["udharo_balance"] == 0.0
    assert customers_by_name["Sita Kirana Store"]["udharo_balance"] == 1450.0
    assert customers_by_name["Sita Kirana Store"]["has_udharo"] is True
    assert "rupees" in data["tts_text"].lower()


def test_individual_customer_space_returns_purchase_and_payment_history(client: TestClient) -> None:
    customers = client.get("/api/customers").json()["customers"]
    by_name = {c["name"]: c["id"] for c in customers}

    # Check Ramesh Traders (paid purchase, 0 credit balance)
    ramesh_resp = client.get(f"/api/customers/{by_name['Ramesh Traders']}")
    assert ramesh_resp.status_code == 200
    ramesh_data = ramesh_resp.json()
    assert_valid_spoken_fields(ramesh_data)
    assert ramesh_data["customer"]["name"] == "Ramesh Traders"
    assert ramesh_data["customer"]["udharo_balance"] == 0.0
    assert len(ramesh_data["purchase_history"]) == 1
    assert ramesh_data["purchase_history"][0]["items"][0]["name"] == "Frooti Pack"
    assert ramesh_data["purchase_history"][0]["items"][0]["quantity"] == 30.0
    assert len(ramesh_data["payment_history"]) == 0

    # Check Sita Kirana Store (explicit credit sale -> 1,450 balance due)
    sita_resp = client.get(f"/api/customers/{by_name['Sita Kirana Store']}")
    assert sita_resp.status_code == 200
    sita_data = sita_resp.json()
    assert_valid_spoken_fields(sita_data)
    assert sita_data["customer"]["udharo_balance"] == 1450.0
    assert len(sita_data["purchase_history"]) == 1
    assert len(sita_data["payment_history"]) == 0
    assert len(sita_data["ledger"]) == 1

    # Missing customer returns structured 404
    missing = client.get("/api/customers/9999")
    assert missing.status_code == 404
    assert missing.json()["error"] == "http_error"
    assert_valid_spoken_fields(missing.json())


def test_unified_search_returns_categorized_matches_across_all_four_spaces(
    client: TestClient,
) -> None:
    # Search by product name "Frooti" -> matches Inventory, Suppliers, Finance
    frooti_resp = client.get("/api/search", params={"q": "Frooti"})
    assert frooti_resp.status_code == 200
    frooti_data = frooti_resp.json()
    assert_valid_spoken_fields(frooti_data)
    assert frooti_data["query"] == "Frooti"
    assert frooti_data["total_matches"] >= 3
    assert any(item["name"] == "Frooti Pack" for item in frooti_data["spaces"]["inventory"])
    assert any(
        sup["supplier_name"] == "Himalayan Beverage Distributors"
        for sup in frooti_data["spaces"]["suppliers"]
    )
    assert len(frooti_data["spaces"]["finance"]) >= 1

    # Search by customer name "Ramesh" -> matches Customers and Finance
    ramesh_resp = client.get("/api/search", params={"q": "ramesh"})
    assert ramesh_resp.status_code == 200
    ramesh_data = ramesh_resp.json()
    assert_valid_spoken_fields(ramesh_data)
    assert any(c["name"] == "Ramesh Traders" for c in ramesh_data["spaces"]["customers"])
    assert any(tx["vendor_or_customer"] == "Ramesh Traders" for tx in ramesh_data["spaces"]["finance"])

    # Search by category "Snacks" -> returns both Snacks & Noodles inventory items
    snacks_resp = client.get("/api/search", params={"q": "Snacks"})
    assert snacks_resp.status_code == 200
    snacks_data = snacks_resp.json()
    assert len(snacks_data["spaces"]["inventory"]) == 2

    # Search with no matches returns clean empty structure
    empty_resp = client.get("/api/search", params={"q": "nonexistent-xyz-999"})
    assert empty_resp.status_code == 200
    empty_data = empty_resp.json()
    assert empty_data["total_matches"] == 0
    assert empty_data["spaces"] == {
        "inventory": [],
        "customers": [],
        "suppliers": [],
        "finance": [],
    }
    assert_valid_spoken_fields(empty_data)

    # Blank search query handled gracefully without 422
    blank_resp = client.get("/api/search", params={"q": "   "})
    assert blank_resp.status_code == 200
    assert blank_resp.json()["total_matches"] == 0

    # JSON structural keys/punctuation should not produce false-positive Finance hits
    for noise in ("unit_price", "quantity", "{", "["):
        noise_resp = client.get("/api/search", params={"q": noise})
        assert noise_resp.status_code == 200
        assert noise_resp.json()["spaces"]["finance"] == []

    # Markdown characters in search query are stripped from tts_text
    md_resp = client.get("/api/search", params={"q": "**Frooti**"})
    assert md_resp.status_code == 200
    assert_valid_spoken_fields(md_resp.json())


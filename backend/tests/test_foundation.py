"""End-to-end tests for Ticket 01: Core Factory Foundation, Demo Reset & Error Handling."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from aastra.config import Settings
from aastra.main import create_app

VALID_HUD_STATES = {"idle", "thinking", "awaiting_confirmation", "success", "alert"}
MARKDOWN_TOKENS = ("**", "##", "```")


def assert_valid_spoken_fields(payload: dict[str, object]) -> None:
    """Verify HUD state and markdown-free spoken summary on a response payload."""
    assert payload["hud_state"] in VALID_HUD_STATES
    tts_text = payload["tts_text"]
    assert isinstance(tts_text, str) and len(tts_text.strip()) > 0
    for token in MARKDOWN_TOKENS:
        assert token not in tts_text


def test_health_check_reports_db_and_provider_without_leaking_key(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["llm_provider"] == "mock"
    assert data["llm_model"] == "gemini-2.5-flash"
    assert data["vision_model"] == "gemini-2.5-flash"
    assert "super-secret-do-not-leak" not in response.text
    assert_valid_spoken_fields(data)


def test_cors_and_interactive_docs_available(client: TestClient) -> None:
    preflight = client.options(
        "/api/inventory",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"
    external = client.options("/api/inventory", headers={
        "Origin": "https://example.org", "Access-Control-Request-Method": "GET",
    })
    assert external.status_code == 400

    docs_response = client.get("/docs")
    assert docs_response.status_code == 200
    assert "Swagger UI" in docs_response.text


def test_retired_stock_sheet_upload_endpoint_returns_404(client: TestClient) -> None:
    response = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("stock.csv", b"Name,Qty\nBiscuits,10\n", "text/csv")},
    )
    assert response.status_code == 404


def test_inventory_space_groups_by_category_with_low_stock_flags(client: TestClient) -> None:
    response = client.get("/api/inventory")
    assert response.status_code == 200
    data = response.json()
    assert_valid_spoken_fields(data)

    summary = data["summary"]
    assert summary["total_items"] == 5
    assert summary["total_categories"] == 4
    # Wai Wai Noodles (12<=20), Cooking Oil (10<=12)
    assert summary["low_stock_count"] == 2
    assert summary["total_inventory_value_npr"] > 0

    categories = {group["category"]: group for group in data["categories"]}
    assert set(categories.keys()) == {
        "Beverages",
        "Dairy & Confectionery",
        "Groceries & Essentials",
        "Snacks & Noodles",
    }

    beverages = {item["name"]: item for item in categories["Beverages"]["items"]}
    assert "Frooti Pack" in beverages
    assert beverages["Frooti Pack"]["is_low_stock"] is False

    snacks = {item["name"]: item for item in categories["Snacks & Noodles"]["items"]}
    assert snacks["Biscuits"]["is_low_stock"] is False
    assert snacks["Wai Wai Noodles"]["is_low_stock"] is True


def test_active_alerts_returns_low_stock_and_credit_alerts(client: TestClient) -> None:
    response = client.get("/api/alerts")
    assert response.status_code == 200
    data = response.json()
    assert_valid_spoken_fields(data)

    summary = data["summary"]
    assert summary["total_active"] == 3
    assert summary["by_type"]["low_stock"] == 2
    assert summary["by_type"]["udharo_overdue"] == 1
    assert all(alert["is_resolved"] is False for alert in data["alerts"])


def _flat_inventory(client: TestClient) -> list[dict[str, object]]:
    data = client.get("/api/inventory").json()
    return [item for group in data["categories"] for item in group["items"]]


def test_reset_demo_produces_minimal_priced_npr_dataset(client: TestClient) -> None:
    # Pollute the workspace first so the reset has junk to clear.
    junk = client.post(
        "/api/inventory",
        json={"name": "Junk Test Item", "quantity": 1, "unit": "pcs", "unit_cost": 1, "selling_price": 2},
    )
    assert junk.status_code in (200, 201)

    reset = client.post("/api/demo/reset")
    assert reset.status_code == 200
    counts = reset.json()["seeded_counts"]
    assert counts["inventory_items"] == 5
    assert counts["customers"] == 4
    assert counts["transactions"] == 5

    items = {item["name"]: item for item in _flat_inventory(client)}
    assert set(items) == {"Biscuits", "Whole Milk", "Wai Wai Noodles", "Frooti Pack", "Cooking Oil"}
    assert items["Biscuits"]["unit"] == "packet"
    assert items["Whole Milk"]["unit"] == "Gallon"
    for item in items.values():
        assert item["unit_cost"] > 0
        assert item["selling_price"] > item["unit_cost"]
        assert item["quantity"] > 0
        assert item["reorder_threshold"] > 0

    parties = {c["name"]: c for c in client.get("/api/customers").json()["customers"]}
    assert set(parties) == {"Nitin Sharma", "Ramesh Traders", "Sita Kirana Store", "Himalayan Mart"}
    assert {n for n, c in parties.items() if c["is_favorite"]} == {"Nitin Sharma", "Ramesh Traders"}
    assert {n for n, c in parties.items() if c["party_type"] == "retailer"} == {
        "Ramesh Traders",
        "Himalayan Mart",
    }

    transactions = client.get("/api/transactions").json()["transactions"]
    assert len(transactions) == 5
    assert {tx["type"] for tx in transactions} == {"sale", "purchase", "expense"}
    assert all(tx["total_amount"] > 0 for tx in transactions)
    # Exactly one small explicit credit balance; every other sale is paid in cash.
    credit_sales = [tx for tx in transactions if tx["payment_status"] != "paid"]
    assert len(credit_sales) == 1
    assert credit_sales[0]["vendor_or_customer"] == "Sita Kirana Store"


def test_demo_reset_is_repeatable_with_identical_results(
    client: TestClient, temp_db_path: Path
) -> None:
    # Mutate database directly to simulate dirty state before reset
    conn = sqlite3.connect(str(temp_db_path))
    conn.execute("UPDATE inventory SET quantity = 999 WHERE name = 'Biscuits'")
    conn.execute("DELETE FROM alerts")
    conn.commit()
    conn.close()

    first_reset = client.post("/api/demo/reset")
    assert first_reset.status_code == 200
    first_reset_data = first_reset.json()
    assert first_reset_data["status"] == "ok"
    assert_valid_spoken_fields(first_reset_data)

    first_inventory = client.get("/api/inventory").json()
    first_alerts = client.get("/api/alerts").json()

    first_customers = client.get("/api/customers").json()
    first_transactions = client.get("/api/transactions").json()

    second_reset = client.post("/api/demo/reset")
    assert second_reset.status_code == 200
    assert second_reset.json() == first_reset_data
    assert client.get("/api/inventory").json() == first_inventory
    assert client.get("/api/alerts").json() == first_alerts
    assert client.get("/api/customers").json() == first_customers
    assert client.get("/api/transactions").json() == first_transactions


def test_seed_data_includes_favourites_and_clean_verified_ledger(
    client: TestClient, temp_db_path: Path
) -> None:
    # Trigger lifespan seeding via health check
    assert client.get("/health").status_code == 200

    conn = sqlite3.connect(str(temp_db_path))
    conn.row_factory = sqlite3.Row
    try:
        ramesh = conn.execute("SELECT * FROM customers WHERE name = 'Ramesh Traders'").fetchone()
        assert ramesh is not None
        assert ramesh["udharo_balance"] == 0.0
        assert ramesh["total_purchases"] == 3600.0
        assert ramesh["is_favorite"] == 1

        tx_rows = conn.execute("SELECT type, total_amount, audit_status FROM transactions").fetchall()
        assert len(tx_rows) == 5
        assert all(row["audit_status"] == "verified" for row in tx_rows)

        revenue = sum(row["total_amount"] for row in tx_rows if row["type"] == "sale")
        expenses = sum(row["total_amount"] for row in tx_rows if row["type"] in ("purchase", "expense"))
        assert revenue - expenses > 0
    finally:
        conn.close()


def test_structured_errors_never_leak_tracebacks(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)

    @app.get("/_test_boom")
    def boom() -> None:
        raise RuntimeError("sensitive internal stack detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        not_found = client.get("/api/does-not-exist")
        assert not_found.status_code == 404
        nf_data = not_found.json()
        assert nf_data["error"] == "http_error"
        assert nf_data["status_code"] == 404
        assert_valid_spoken_fields(nf_data)

        server_err = client.get("/_test_boom", headers={"Origin": "http://localhost:5173"})
        assert server_err.status_code == 500
        assert server_err.headers.get("access-control-allow-origin") == "http://localhost:5173"
        err_data = server_err.json()
        assert err_data["error"] == "internal_server_error"
        assert err_data["status_code"] == 500
        assert "Traceback" not in server_err.text
        assert "sensitive internal stack detail" not in server_err.text
        assert_valid_spoken_fields(err_data)

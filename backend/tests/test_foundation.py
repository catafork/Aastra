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
    assert preflight.headers.get("access-control-allow-origin") == "*"

    docs_response = client.get("/docs")
    assert docs_response.status_code == 200
    assert "Swagger UI" in docs_response.text


def test_inventory_space_groups_by_category_with_low_stock_flags(client: TestClient) -> None:
    response = client.get("/api/inventory")
    assert response.status_code == 200
    data = response.json()
    assert_valid_spoken_fields(data)

    summary = data["summary"]
    assert summary["total_items"] == 10
    assert summary["total_categories"] == 4
    # Real Apple Juice (12<=15), Wai Wai (8<=10), Lays (15<=15), Sugar (4<=6)
    assert summary["low_stock_count"] == 4
    assert summary["total_inventory_value_npr"] > 0

    categories = {group["category"]: group for group in data["categories"]}
    assert set(categories.keys()) == {
        "Beverages",
        "Dairy & Confectionery",
        "Raw Materials & Packaging",
        "Snacks & Noodles",
    }

    beverages = {item["name"]: item for item in categories["Beverages"]["items"]}
    assert "Frooti Mango Pack" in beverages
    assert beverages["Frooti Mango Pack"]["is_low_stock"] is False
    assert beverages["Real Apple Juice 1L"]["is_low_stock"] is True

    snacks = {item["name"]: item for item in categories["Snacks & Noodles"]["items"]}
    # Boundary condition: quantity == reorder_threshold is flagged low stock
    assert snacks["Lays Classic Salted Box"]["is_low_stock"] is True


def test_active_alerts_returns_low_stock_and_bill_discrepancy(client: TestClient) -> None:
    response = client.get("/api/alerts")
    assert response.status_code == 200
    data = response.json()
    assert_valid_spoken_fields(data)

    summary = data["summary"]
    assert summary["total_active"] == 6
    assert summary["by_type"]["low_stock"] == 4
    assert summary["by_type"]["bill_discrepancy"] == 1
    assert summary["by_type"]["udharo_overdue"] == 1
    assert all(alert["is_resolved"] is False for alert in data["alerts"])


def test_demo_reset_is_repeatable_with_identical_results(
    client: TestClient, temp_db_path: Path
) -> None:
    # Mutate database directly to simulate dirty state before reset
    conn = sqlite3.connect(str(temp_db_path))
    conn.execute("UPDATE inventory SET quantity = 999 WHERE name = 'Frooti Mango Pack'")
    conn.execute("DELETE FROM alerts")
    conn.commit()
    conn.close()

    first_reset = client.post("/api/demo/reset")
    assert first_reset.status_code == 200
    first_reset_data = first_reset.json()
    assert first_reset_data["status"] == "ok"
    assert first_reset_data["starting_tier"] == "Silver"
    assert_valid_spoken_fields(first_reset_data)

    first_inventory = client.get("/api/inventory").json()
    first_alerts = client.get("/api/alerts").json()

    second_reset = client.post("/api/demo/reset")
    assert second_reset.status_code == 200
    assert second_reset.json() == first_reset_data
    assert client.get("/api/inventory").json() == first_inventory
    assert client.get("/api/alerts").json() == first_alerts


def test_seed_data_includes_ramesh_and_starts_in_silver_tier_math(
    client: TestClient, temp_db_path: Path
) -> None:
    # Trigger lifespan seeding via health check
    assert client.get("/health").status_code == 200

    conn = sqlite3.connect(str(temp_db_path))
    conn.row_factory = sqlite3.Row
    try:
        ramesh = conn.execute("SELECT * FROM customers WHERE name = 'Ramesh'").fetchone()
        assert ramesh is not None
        assert ramesh["udharo_balance"] == 0.0
        assert ramesh["total_purchases"] == 3600.0

        # Verify Silver-tier math: 9 verified + 1 flagged, 1 unresolved bill_discrepancy alert
        tx_rows = conn.execute("SELECT type, total_amount, audit_status FROM transactions").fetchall()
        assert len(tx_rows) == 10
        verified_count = sum(1 for row in tx_rows if row["audit_status"] in ("verified", "corrected"))
        assert verified_count == 9

        unresolved_bill_alerts = conn.execute(
            "SELECT COUNT(*) AS c FROM alerts WHERE alert_type = 'bill_discrepancy' AND is_resolved = 0"
        ).fetchone()["c"]
        assert unresolved_bill_alerts == 1

        hygiene_score = max(0, min(100, round((verified_count / len(tx_rows)) * 100) - 18 * unresolved_bill_alerts))
        assert 65 <= hygiene_score < 85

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
        assert server_err.headers.get("access-control-allow-origin") == "*"
        err_data = server_err.json()
        assert err_data["error"] == "internal_server_error"
        assert err_data["status_code"] == 500
        assert "Traceback" not in server_err.text
        assert "sensitive internal stack detail" not in server_err.text
        assert_valid_spoken_fields(err_data)

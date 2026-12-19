"""End-to-end tests for Ticket 06: Live Business Pulse Suggestions & Nepal Supplier Catalog."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient


def test_business_pulse_suggestions_cover_all_real_db_signals(client: TestClient) -> None:
    """Seeded DB returns prioritized, data-backed cards across discrepancies, low stock, Udharo, and top movers."""
    resp = client.get("/api/suggestions")
    assert resp.status_code == 200
    data = resp.json()

    assert data["hud_state"] == "alert"
    assert data["tts_text"]
    assert "**" not in data["tts_text"]
    assert "```" not in data["tts_text"]

    summary = data["summary"]
    assert summary["total_suggestions"] >= 4
    assert summary["high_priority_count"] >= 1
    assert summary["low_stock_items_count"] == 4
    assert summary["unresolved_discrepancies_count"] == 1
    assert summary["open_udharo_customers_count"] == 2
    assert summary["total_udharo_receivable_npr"] == 12600.0

    suggestions = data["suggestions"]
    assert len(suggestions) == summary["total_suggestions"]

    # Priorities must be ordered high -> medium -> low.
    priority_rank = {"high": 0, "medium": 1, "low": 2}
    ranks = [priority_rank[card["priority"]] for card in suggestions]
    assert ranks == sorted(ranks)

    categories = {card["category"] for card in suggestions}
    assert {"bill_discrepancy", "low_stock", "udharo_collection", "top_mover"}.issubset(categories)

    # Discrepancy card references the seeded flagged bill.
    discrepancy_cards = [c for c in suggestions if c["category"] == "bill_discrepancy"]
    assert any("BILL-HBD-2026-041" in c["description"] for c in discrepancy_cards)

    # Udharo cards prioritize highest/oldest balance (Himalayan Mart Rs. 7,800).
    udharo_cards = [c for c in suggestions if c["category"] == "udharo_collection"]
    assert udharo_cards[0]["title"].startswith("Collect Udharo from Himalayan Mart")
    assert udharo_cards[0]["metrics"]["udharo_balance_npr"] == 7800.0

    # Low-stock cards include Refined Sugar Sack 50kg and Wai Wai Chicken Noodles Carton.
    low_stock_titles = " ".join(c["title"] for c in suggestions if c["category"] == "low_stock")
    assert "Refined Sugar Sack 50kg" in low_stock_titles
    assert "Wai Wai Chicken Noodles Carton" in low_stock_titles

    # Top-mover cards reflect confirmed sales from SQLite.
    top_mover_cards = [c for c in suggestions if c["category"] == "top_mover"]
    assert len(top_mover_cards) >= 1
    assert top_mover_cards[0]["metrics"]["units_sold"] > 0
    assert top_mover_cards[0]["metrics"]["revenue_npr"] > 0


def test_business_pulse_reacts_immediately_to_live_db_changes(client: TestClient) -> None:
    """Confirming a restock and a new Udharo sale immediately updates Business Pulse suggestions."""
    # 1. Restock Wai Wai Chicken Noodles Carton above its reorder threshold (8 -> 30).
    restock_chat = client.post(
        "/api/chat",
        json={"message": "Add 22 cartons of Wai Wai Chicken Noodles Carton"},
    )
    assert restock_chat.status_code == 200
    action_id = restock_chat.json()["pending_action"]["id"]
    confirm_restock = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_restock.status_code == 200

    # 2. Record a new Udharo sale for Ramesh (12 packs of Frooti = Rs. 1,440).
    sale_chat = client.post(
        "/api/chat",
        json={"message": "Ramesh took 12 packs of Frooti on udharo"},
    )
    assert sale_chat.status_code == 200
    sale_action_id = sale_chat.json()["pending_action"]["id"]
    confirm_sale = client.post(f"/api/actions/{sale_action_id}/confirm")
    assert confirm_sale.status_code == 200

    resp = client.get("/api/suggestions")
    assert resp.status_code == 200
    data = resp.json()

    # Low stock count dropped from 4 to 3 and Wai Wai is no longer flagged low stock.
    assert data["summary"]["low_stock_items_count"] == 3
    low_stock_titles = " ".join(
        c["title"] for c in data["suggestions"] if c["category"] == "low_stock"
    )
    assert "Wai Wai Chicken Noodles Carton" not in low_stock_titles

    # Udharo receivable grew from Rs. 12,600 to Rs. 14,040 and Ramesh now has an Udharo card.
    assert data["summary"]["open_udharo_customers_count"] == 3
    assert data["summary"]["total_udharo_receivable_npr"] == 14040.0
    udharo_titles = " ".join(
        c["title"] for c in data["suggestions"] if c["category"] == "udharo_collection"
    )
    assert "Ramesh" in udharo_titles


def test_supplier_research_returns_nepal_catalog_and_logs_to_sqlite(
    client: TestClient,
    temp_db_path: Path,
) -> None:
    """Supplier research returns deterministic Nepal catalog options, reorder math, and writes research_logs."""
    resp = client.get("/api/suppliers/research", params={"item": "Wai Wai"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["query"] == "Wai Wai"
    assert data["matched_inventory_item"] is not None
    assert data["matched_inventory_item"]["name"] == "Wai Wai Chicken Noodles Carton"
    assert data["recommended_reorder_quantity"] > 0
    assert data["unit"] == "cartons"
    assert data["current_unit_cost_npr"] == 520.0
    assert len(data["suppliers"]) >= 2

    # Suppliers are sorted by estimated_total_npr ascending.
    totals = [s["estimated_total_npr"] for s in data["suppliers"]]
    assert totals == sorted(totals)

    best = data["best_option"]
    assert best is not None
    assert best["supplier_name"] == data["suppliers"][0]["supplier_name"]
    assert data["estimated_best_total_npr"] == best["estimated_total_npr"]
    assert data["research_log_id"] > 0
    assert data["hud_state"] == "success"
    assert data["tts_text"]
    assert "**" not in data["tts_text"]

    # Verify persistence in SQLite research_logs table.
    conn = sqlite3.connect(str(temp_db_path))
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT * FROM research_logs WHERE id = ?",
            (data["research_log_id"],),
        ).fetchone()
    finally:
        conn.close()

    assert row is not None
    assert row["query"] == "Wai Wai"
    assert "Wai Wai" in row["summary"]
    sources = json.loads(row["sources_json"])
    assert isinstance(sources, list)
    assert len(sources) == len(data["suppliers"])
    assert row["recommended_action"]


def test_supplier_research_unknown_item_fallback_and_empty_query_validation(
    client: TestClient,
) -> None:
    """Unknown items fall back cleanly to Nepal wholesale catalog; blank queries return 422."""
    fallback_resp = client.get("/api/suppliers/research", params={"item": "Organic Honey Jar"})
    assert fallback_resp.status_code == 200
    data = fallback_resp.json()

    assert data["matched_inventory_item"] is None
    assert data["recommended_reorder_quantity"] > 0
    assert len(data["suppliers"]) >= 2
    assert data["best_option"] is not None
    assert data["research_log_id"] > 0
    assert data["hud_state"] == "success"

    empty_resp = client.get("/api/suppliers/research", params={"item": "   "})
    assert empty_resp.status_code == 422
    err = empty_resp.json()
    assert err["error"] == "validation_error"
    assert err["hud_state"] == "alert"


def test_brain_chat_uses_live_business_pulse_and_supplier_research(
    client: TestClient,
    temp_db_path: Path,
) -> None:
    """Chatting about factory priorities or supplier prices uses live Business Pulse and Nepal catalog."""
    pulse_chat = client.post(
        "/api/chat",
        json={"message": "What should I focus on today? Give me business suggestions"},
    )
    assert pulse_chat.status_code == 200
    pulse_data = pulse_chat.json()
    assert pulse_data["pending_action"] is None
    assert pulse_data["hud_state"] in ("idle", "alert")
    assert "**" not in pulse_data["tts_text"]
    # Grounded in real SQLite factory data.
    reply_lower = pulse_data["reply"].lower()
    assert any(term in reply_lower for term in ("bill", "low stock", "udharo", "himalayan"))

    supplier_chat = client.post(
        "/api/voice",
        json={"transcript": "Compare supplier prices for Frooti Mango Pack"},
    )
    assert supplier_chat.status_code == 200
    sup_data = supplier_chat.json()
    assert sup_data["pending_action"] is None
    assert "frooti" in sup_data["reply"].lower()
    assert "rs." in sup_data["reply"].lower()
    assert "**" not in sup_data["tts_text"]

    # Confirm the chat-triggered supplier lookup was logged to research_logs.
    conn = sqlite3.connect(str(temp_db_path))
    try:
        count = conn.execute("SELECT COUNT(*) FROM research_logs").fetchone()[0]
    finally:
        conn.close()
    assert count >= 1


def test_zero_cost_and_out_of_stock_edge_cases(client: TestClient) -> None:
    """Zero-cost items avoid bogus negative savings, and zero-stock items get high priority."""
    csv_bytes = b"Product,Qty,Reorder Level\nZero Cost Widget,0 pcs,0\n"
    upload_resp = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("zero_cost.csv", csv_bytes, "text/csv")},
    )
    assert upload_resp.status_code == 200
    action_id = upload_resp.json()["pending_action"]["id"]
    confirm_resp = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_resp.status_code == 200

    # Supplier research on a zero-cost item must not report negative savings vs Rs. 0.
    research_resp = client.get("/api/suppliers/research", params={"item": "Zero Cost Widget"})
    assert research_resp.status_code == 200
    r_data = research_resp.json()
    assert r_data["current_unit_cost_npr"] == 0.0
    assert r_data["best_option"]["savings_vs_current_npr"] is None
    assert r_data["potential_savings_npr"] == 0.0

    # Zero-stock item must be high priority in Business Pulse even when threshold is 0.
    pulse_resp = client.get("/api/suggestions")
    assert pulse_resp.status_code == 200
    matching_cards = [
        c
        for c in pulse_resp.json()["suggestions"]
        if c["category"] == "low_stock" and "Zero Cost Widget" in c["title"]
    ]
    assert len(matching_cards) == 1
    assert matching_cards[0]["priority"] == "high"


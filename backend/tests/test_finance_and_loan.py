"""End-to-end tests for Ticket 07: Finance Transactions & NPR Loan-Readiness Engine."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from aastra.db import db_session

MARKDOWN_RE = re.compile(r"[`*_#]|\[[^\]]+\]\([^)]+\)")


def _assert_clean_tts(text: str) -> None:
    assert text.strip(), "tts_text must be non-empty"
    assert not MARKDOWN_RE.search(text), f"tts_text must not contain markdown: {text!r}"


def test_transactions_space_lists_confirmed_transactions_and_totals(client: TestClient) -> None:
    """Finance Transactions view returns all seeded transactions, totals, and filter support."""
    resp = client.get("/api/transactions")
    assert resp.status_code == 200
    body = resp.json()

    assert body["hud_state"] in ("idle", "alert")
    _assert_clean_tts(body["tts_text"])

    summary = body["summary"]
    assert summary["total_transactions"] == 10
    assert summary["verified_count"] == 9
    assert summary["flagged_count"] == 1
    assert summary["corrected_count"] == 0
    assert summary["total_revenue_npr"] == 56900.0
    assert summary["total_expenses_npr"] == 41800.0
    assert summary["net_profit_npr"] == 15100.0

    transactions = body["transactions"]
    assert len(transactions) == 10
    flagged = [tx for tx in transactions if tx["audit_status"] == "flagged"]
    assert len(flagged) == 1
    assert flagged[0]["bill_number"] == "BILL-HBD-2026-041"
    assert flagged[0]["total_amount"] == 12500.0

    # Optional filters by type and audit_status work cleanly.
    sales_resp = client.get("/api/transactions", params={"tx_type": "sale"})
    assert sales_resp.status_code == 200
    assert len(sales_resp.json()["transactions"]) == 5

    flagged_resp = client.get("/api/transactions", params={"audit_status": "flagged"})
    assert flagged_resp.status_code == 200
    assert len(flagged_resp.json()["transactions"]) == 1


def test_loan_readiness_seeded_silver_tier_math_factors_and_improvements(
    client: TestClient,
) -> None:
    """Seeded database deterministically computes Silver tier, 72 Hygiene Score, and NPR credit."""
    resp = client.get("/api/finance/loan-readiness")
    assert resp.status_code == 200
    body = resp.json()

    assert body["hud_state"] == "alert"  # Unresolved discrepancy alert present
    _assert_clean_tts(body["tts_text"])
    assert "Silver" in body["tts_text"]
    assert "rupees" in body["tts_text"].lower()

    # Deterministic financial metrics from seeded Nepal factory data.
    assert body["total_revenue"] == 56900.0
    assert body["total_expenses"] == 41800.0
    assert body["net_profit"] == 15100.0
    assert body["profit_margin"] == 26.54
    assert body["inventory_asset_value"] == 90050.0
    assert body["total_udharo_receivable"] == 12600.0

    # Record Hygiene Score: 9/10 verified (90%) - 18 penalty for 1 unresolved discrepancy = 72.
    assert body["total_transactions"] == 10
    assert body["verified_or_corrected_transactions"] == 9
    assert body["flagged_transactions"] == 1
    assert body["unresolved_discrepancy_alerts"] == 1
    assert body["record_hygiene_score"] == 72

    # Tier and Eligible Credit Estimate in NPR capped at NPR 15,00,000.
    assert body["tier"] == "Silver"
    assert body["max_credit_cap_npr"] == 1_500_000
    assert body["eligible_credit_npr"] == 30548

    # Transparent factor breakdown and concrete improvement actions.
    assert len(body["factors"]) >= 4
    factor_keys = {f["key"] for f in body["factors"]}
    assert {"record_hygiene", "profitability", "inventory_assets", "udharo_receivable"}.issubset(
        factor_keys
    )

    actions = body["improvement_actions"]
    assert len(actions) >= 1
    assert any(
        "discrepancy" in a["title"].lower() or "bill" in a["title"].lower()
        for a in actions
    )
    discrepancy_action = next(
        a for a in actions if "discrepancy" in a["title"].lower() or "bill" in a["title"].lower()
    )
    assert discrepancy_action["estimated_credit_unlock_npr"] > 0


def test_silver_to_gold_live_demo_flow_on_bill_resolution(client: TestClient) -> None:
    """Fixing the seeded flagged bill visibly upgrades the factory from Silver to Gold tier."""
    before = client.get("/api/finance/loan-readiness").json()
    assert before["tier"] == "Silver"
    assert before["record_hygiene_score"] == 72
    assert before["unresolved_discrepancy_alerts"] == 1
    assert before["eligible_credit_npr"] == 30548

    # Upload the corrected supplier bill (default mock resolves seeded BILL-HBD-2026-041).
    upload_resp = client.post(
        "/api/bills/upload",
        files={"file": ("supplier_bill.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert upload_resp.status_code == 200
    action_id = upload_resp.json()["pending_action"]["id"]

    # Before 1-click confirmation, factory is still in Silver tier.
    still_silver = client.get("/api/finance/loan-readiness").json()
    assert still_silver["tier"] == "Silver"
    assert still_silver["record_hygiene_score"] == 72

    # Confirm in 1 click -> resolves flagged bill & alert, updates matched stock.
    confirm_resp = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["status"] == "confirmed"

    # Immediately verify Gold tier upgrade and higher Eligible Credit in NPR.
    after = client.get("/api/finance/loan-readiness").json()
    assert after["tier"] == "Gold"
    assert after["hud_state"] == "success"
    assert after["record_hygiene_score"] == 100
    assert after["flagged_transactions"] == 0
    assert after["unresolved_discrepancy_alerts"] == 0
    assert after["verified_or_corrected_transactions"] == 10
    assert after["total_expenses"] == 40700.0
    assert after["net_profit"] == 16200.0
    assert after["inventory_asset_value"] == 100810.0
    assert after["eligible_credit_npr"] == 45118
    assert after["eligible_credit_npr"] > before["eligible_credit_npr"]
    assert "Gold" in after["tts_text"]
    _assert_clean_tts(after["tts_text"])

    # Demo reset cleanly restores the factory back to Silver tier for the next live demo.
    reset_resp = client.post("/api/demo/reset")
    assert reset_resp.status_code == 200
    after_reset = client.get("/api/finance/loan-readiness").json()
    assert after_reset["tier"] == "Silver"
    assert after_reset["record_hygiene_score"] == 72
    assert after_reset["eligible_credit_npr"] == 30548


def test_loan_readiness_edge_cases_bronze_credit_cap_and_zero_transactions(
    client: TestClient,
    temp_db_path: Path,
) -> None:
    """Verify Bronze tier, credit cap at NPR 15,00,000, <5 tx Gold guard, and empty ledger."""
    # 1. Credit cap at NPR 15,00,000 when revenue is very large.
    with db_session(temp_db_path) as conn:
        conn.execute("UPDATE alerts SET is_resolved = 1 WHERE alert_type = 'bill_discrepancy'")
        conn.execute("UPDATE transactions SET audit_status = 'verified' WHERE audit_status = 'flagged'")
        conn.execute(
            """
            INSERT INTO transactions (
                type, vendor_or_customer, customer_id, payment_status,
                paid_amount, udharo_amount, items_json, subtotal, tax,
                total_amount, bill_number, bill_date, bill_image_path,
                audit_status, audit_notes, created_at
            ) VALUES (
                'sale', 'Mega Distributor', NULL, 'paid',
                10000000.0, 0.0, '[]', 10000000.0, 0.0,
                10000000.0, 'SAL-CAP-001', '2026-12-16', NULL,
                'verified', 'Large wholesale export', '2026-12-16T10:00:00Z'
            )
            """
        )

    capped = client.get("/api/finance/loan-readiness").json()
    assert capped["tier"] == "Gold"
    assert capped["record_hygiene_score"] == 100
    assert capped["eligible_credit_npr"] == 1_500_000

    # 2. Fewer than 5 transactions with 100% hygiene and positive profit stays Silver (not Gold).
    with db_session(temp_db_path) as conn:
        conn.execute("DELETE FROM customer_ledger")
        conn.execute("DELETE FROM transactions")
        for idx in range(4):
            conn.execute(
                """
                INSERT INTO transactions (
                    type, vendor_or_customer, customer_id, payment_status,
                    paid_amount, udharo_amount, items_json, subtotal, tax,
                    total_amount, bill_number, bill_date, bill_image_path,
                    audit_status, audit_notes, created_at
                ) VALUES (
                    'sale', 'Buyer', NULL, 'paid',
                    5000.0, 0.0, '[]', 5000.0, 0.0,
                    5000.0, ?, '2026-12-16', NULL,
                    'verified', 'Clean sale', '2026-12-16T10:00:00Z'
                )
                """,
                (f"SAL-SMALL-{idx}",),
            )

    four_tx = client.get("/api/finance/loan-readiness").json()
    assert four_tx["record_hygiene_score"] == 100
    assert four_tx["net_profit"] == 20000.0
    assert four_tx["total_transactions"] == 4
    assert four_tx["tier"] == "Silver"

    # 3. Negative net profit drops tier to Bronze even with 100% hygiene.
    with db_session(temp_db_path) as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                type, vendor_or_customer, customer_id, payment_status,
                paid_amount, udharo_amount, items_json, subtotal, tax,
                total_amount, bill_number, bill_date, bill_image_path,
                audit_status, audit_notes, created_at
            ) VALUES (
                'expense', 'Heavy Repair', NULL, 'paid',
                50000.0, 0.0, '[]', 50000.0, 0.0,
                50000.0, 'EXP-LOSS-001', '2026-12-16', NULL,
                'verified', 'Emergency equipment repair', '2026-12-16T11:00:00Z'
            )
            """
        )

    loss_report = client.get("/api/finance/loan-readiness").json()
    assert loss_report["net_profit"] == -30000.0
    assert loss_report["tier"] == "Bronze"
    assert loss_report["hud_state"] == "alert"

    # 4. Zero transactions cleanly returns Bronze with 0 hygiene and 0 eligible credit.
    with db_session(temp_db_path) as conn:
        conn.execute("DELETE FROM transactions")

    empty_report = client.get("/api/finance/loan-readiness").json()
    assert empty_report["total_transactions"] == 0
    assert empty_report["record_hygiene_score"] == 0
    assert empty_report["tier"] == "Bronze"
    assert empty_report["eligible_credit_npr"] == 0
    assert empty_report["profit_margin"] == 0.0


def test_aastra_brain_answers_loan_readiness_questions_from_live_engine(
    client: TestClient,
) -> None:
    """Asking AASTRA about loan readiness or credit tier executes immediately with live numbers."""
    resp = client.post(
        "/api/chat",
        json={"message": "What is my loan readiness and eligible credit tier?", "session_id": "loan-test"},
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["pending_action"] is None
    assert "Silver" in body["reply"]
    assert "72" in body["reply"]
    assert "30,548" in body["reply"]
    _assert_clean_tts(body["tts_text"])
    assert "Silver" in body["tts_text"]

    # Voice transcript wrapper runs the exact same loan-readiness path.
    voice_resp = client.post(
        "/api/voice",
        json={"transcript": "Check my Record Hygiene Score and loan readiness", "session_id": "loan-voice"},
    )
    assert voice_resp.status_code == 200
    voice_body = voice_resp.json()
    assert voice_body["pending_action"] is None
    assert "Silver" in voice_body["reply"]
    _assert_clean_tts(voice_body["tts_text"])

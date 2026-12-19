"""End-to-end tests for Ticket 04: Paper Bill Scanner, Deterministic Math Auditor & Smart Split."""

from __future__ import annotations

import json
import re

from fastapi.testclient import TestClient

MARKDOWN_RE = re.compile(r"[`*_#]|\[[^\]]+\]\([^)]+\)")


def _assert_clean_tts(text: str) -> None:
    assert text.strip(), "tts_text must be non-empty"
    assert not MARKDOWN_RE.search(text), f"tts_text must not contain markdown: {text!r}"


def test_bill_upload_catches_line_and_total_math_errors(client: TestClient) -> None:
    """Uploading a bill with intentional line and grand total errors flags every mistake."""
    mock_bill = {
        "vendor_name": "Himalayan Beverage Distributors",
        "bill_number": "BILL-HBD-2026-088",
        "bill_date": "2026-12-16",
        "line_items": [
            {
                "name": "Frooti Mango Pack",
                "quantity": 10,
                "unit_price": 95.0,
                "printed_line_total": 1050.0,  # Wrong! 10 * 95 = 950
            },
            {
                "name": "Real Apple Juice 1L",
                "quantity": 5,
                "unit_price": 210.0,
                "printed_line_total": 1050.0,  # Correct: 5 * 210 = 1050
            },
        ],
        "printed_subtotal": 2100.0,
        "tax": 100.0,
        "printed_total": 2450.0,  # Wrong! 950 + 1050 + 100 = 2100
    }

    resp = client.post(
        "/api/bills/upload",
        files={
            "file": (
                "bill_math_error.png",
                json.dumps(mock_bill).encode("utf-8"),
                "image/png",
            )
        },
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["hud_state"] == "awaiting_confirmation"
    _assert_clean_tts(body["tts_text"])

    audit = body["audit"]
    assert audit["has_errors"] is True
    assert audit["computed_subtotal"] == 2000.0
    assert audit["tax"] == 100.0
    assert audit["computed_total"] == 2100.0
    assert audit["printed_total"] == 2450.0
    assert audit["total_difference"] == 350.0

    issue_types = {issue["issue_type"] for issue in audit["issues"]}
    assert "line_math_error" in issue_types
    assert "subtotal_mismatch" in issue_types
    assert "total_mismatch" in issue_types

    # Staged Pending Action uses the corrected computed total (2100), not printed (2450).
    action = body["pending_action"]
    assert action is not None
    assert action["action_type"] == "record_bill"
    assert action["status"] == "pending"
    assert action["diff_preview"]["corrected_total_npr"] == 2100.0
    assert action["diff_preview"]["printed_total_npr"] == 2450.0


def test_bill_upload_flags_missing_required_fields_and_malformed_files(
    client: TestClient,
) -> None:
    """Missing required bill fields are flagged, and empty/non-image uploads return 400."""
    empty_resp = client.post(
        "/api/bills/upload",
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert empty_resp.status_code == 400
    assert empty_resp.json()["hud_state"] == "alert"
    _assert_clean_tts(empty_resp.json()["tts_text"])

    bad_type_resp = client.post(
        "/api/bills/upload",
        files={"file": ("script.exe", b"MZ-binary", "application/octet-stream")},
    )
    assert bad_type_resp.status_code == 400
    assert bad_type_resp.json()["hud_state"] == "alert"

    missing_resp = client.post(
        "/api/bills/upload",
        files={"file": ("missing_fields_bill.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert missing_resp.status_code == 200
    audit = missing_resp.json()["audit"]
    assert audit["has_errors"] is True
    assert set(audit["missing_fields"]) == {"vendor_name", "bill_date", "bill_number"}


def test_duplicate_bill_detection_primary_and_fallback(client: TestClient) -> None:
    """Duplicate bills are flagged by (vendor, bill_number) and fallback (vendor, date, total)."""
    # Primary check: matches seeded BILL-CG-2026-019 from CG Foods Wholesale Hub.
    primary_resp = client.post(
        "/api/bills/upload",
        files={"file": ("duplicate_cg_bill.jpg", b"fake-jpeg", "image/jpeg")},
    )
    assert primary_resp.status_code == 200
    primary_audit = primary_resp.json()["audit"]
    assert primary_audit["is_duplicate"] is True
    assert primary_audit["duplicate_match_type"] == "vendor_and_bill_number"
    assert primary_audit["duplicate_transaction_id"] is not None
    assert any(i["issue_type"] == "duplicate_bill" for i in primary_audit["issues"])

    # Fallback check: bill_number is missing, matches by (vendor, bill_date, total_amount).
    fallback_resp = client.post(
        "/api/bills/upload",
        files={"file": ("duplicate_no_num_cg.jpg", b"fake-jpeg", "image/jpeg")},
    )
    assert fallback_resp.status_code == 200
    fallback_audit = fallback_resp.json()["audit"]
    assert fallback_audit["is_duplicate"] is True
    assert fallback_audit["duplicate_match_type"] == "vendor_date_and_total"
    assert fallback_audit["duplicate_transaction_id"] is not None


def test_smart_split_previews_matched_stock_and_unmatched_items_without_mutating(
    client: TestClient,
) -> None:
    """Smart Split previews exact before/after stock (accumulating repeat SKUs) and flags unmatched items."""
    mock_bill = {
        "vendor_name": "Himalayan Beverage Distributors",
        "bill_number": "BILL-HBD-2026-091",
        "bill_date": "2026-12-16",
        "line_items": [
            {
                "name": "frooti pack",  # Case-insensitive match (seeded qty: 48)
                "quantity": 10,
                "unit_price": 95.0,
                "printed_line_total": 950.0,
            },
            {
                "name": "Frooti Pack",  # Second line for same SKU (+5 -> total +15 -> 63)
                "quantity": 5,
                "unit_price": 95.0,
                "printed_line_total": 475.0,
            },
            {
                "name": "Plastic Delivery Crate Deposit",  # Unmatched physical item
                "quantity": 2,
                "unit_price": 250.0,
                "printed_line_total": 500.0,
            },
        ],
        "printed_subtotal": 1925.0,
        "tax": 0.0,
        "printed_total": 1925.0,
    }

    before_inventory = client.get("/api/inventory").json()
    before_item_count = before_inventory["summary"]["total_items"]

    resp = client.post(
        "/api/bills/upload",
        files={"file": ("smart_split.png", json.dumps(mock_bill).encode("utf-8"), "image/png")},
    )
    assert resp.status_code == 200
    body = resp.json()

    matched = body["smart_split"]["matched_items"]
    unmatched = body["smart_split"]["unmatched_items"]
    assert len(matched) == 2
    assert matched[0]["quantity_before"] == 48.0
    assert matched[0]["quantity_after"] == 58.0
    assert matched[1]["quantity_before"] == 58.0
    assert matched[1]["quantity_after"] == 63.0

    assert len(unmatched) == 1
    assert unmatched[0]["name"] == "Plastic Delivery Crate Deposit"

    # Diff preview aggregates both lines for Frooti Mango Pack cleanly (48 -> 63, delta +15).
    stock_updates = body["pending_action"]["diff_preview"]["stock_updates"]
    assert len(stock_updates) == 1
    assert stock_updates[0]["before"] == 48.0
    assert stock_updates[0]["after"] == 63.0
    assert stock_updates[0]["delta"] == 15.0

    # Zero mutations happened before confirmation.
    after_inventory = client.get("/api/inventory").json()
    assert after_inventory["summary"]["total_items"] == before_item_count


def test_confirm_record_bill_updates_stock_resolves_discrepancy_and_keeps_skus_clean(
    client: TestClient,
) -> None:
    """Confirming a staged bill saves corrected total, restocks matched items, and resolves alerts."""
    upload_resp = client.post(
        "/api/bills/upload",
        files={"file": ("supplier_bill.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert upload_resp.status_code == 200
    upload_body = upload_resp.json()
    action_id = upload_body["pending_action"]["id"]
    assert upload_body["audit"]["has_errors"] is True
    assert upload_body["audit"]["is_duplicate"] is False

    # Confirm in 1 click (no body required).
    confirm_resp = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_resp.status_code == 200
    confirm_body = confirm_resp.json()
    assert confirm_body["status"] == "confirmed"
    assert confirm_body["hud_state"] == "success"
    _assert_clean_tts(confirm_body["tts_text"])
    assert confirm_body["dashboard_state"] is not None

    # Inventory count stayed at 5 (no junk SKU created for Plastic Delivery Crate Deposit).
    inv_resp = client.get("/api/inventory").json()
    assert inv_resp["summary"]["total_items"] == 5
    items_by_name = {
        item["name"]: item
        for group in inv_resp["categories"]
        for item in group["items"]
    }
    assert items_by_name["Frooti Pack"]["quantity"] == 148.0
    assert items_by_name["Cooking Oil"]["quantity"] == 16.0
    assert items_by_name["Cooking Oil"]["is_low_stock"] is False

    # Cooking Oil low_stock alert is resolved!
    alerts_resp = client.get("/api/alerts").json()
    assert not any("Cooking Oil" in a["message"] for a in alerts_resp["alerts"])

    # Search Finance for BILL-HBD-2026-041: single corrected transaction with Rs. 11,580 total.
    search_resp = client.get("/api/search", params={"q": "BILL-HBD-2026-041"}).json()
    finance_hits = search_resp["spaces"]["finance"]
    assert len(finance_hits) == 1
    assert finance_hits[0]["audit_status"] == "corrected"
    assert finance_hits[0]["total_amount"] == 11580.0

    # Double confirm is cleanly rejected with 409.
    dup_confirm = client.post(f"/api/actions/{action_id}/confirm")
    assert dup_confirm.status_code == 409


def test_confirm_new_clean_bill_then_reupload_flags_duplicate_and_cancel_leaves_data_untouched(
    client: TestClient,
) -> None:
    """Confirming a new bill inserts a verified transaction; re-uploading flags duplicate; cancel is safe."""
    upload_resp = client.post(
        "/api/bills/upload",
        files={"file": ("clean_bill.png", b"fake-png", "image/png")},
    )
    assert upload_resp.status_code == 200
    body = upload_resp.json()
    assert body["audit"]["has_errors"] is False
    assert body["audit"]["is_duplicate"] is False
    action_id = body["pending_action"]["id"]

    confirm_resp = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_resp.status_code == 200

    # Verify transaction is recorded as 'verified'.
    search_resp = client.get("/api/search", params={"q": "BILL-HBD-2026-099"}).json()
    finance_hits = search_resp["spaces"]["finance"]
    assert len(finance_hits) == 1
    assert finance_hits[0]["audit_status"] == "verified"
    assert finance_hits[0]["total_amount"] == 1900.0

    # Uploading the exact same bill again flags it as a duplicate.
    reupload_resp = client.post(
        "/api/bills/upload",
        files={"file": ("clean_bill.png", b"fake-png", "image/png")},
    )
    assert reupload_resp.status_code == 200
    reupload_body = reupload_resp.json()
    assert reupload_body["audit"]["is_duplicate"] is True
    assert reupload_body["audit"]["duplicate_match_type"] == "vendor_and_bill_number"

    # Cancelling the duplicate bill's Pending Action leaves inventory unchanged.
    inv_before = client.get("/api/inventory").json()
    cancel_resp = client.post(f"/api/actions/{reupload_body['pending_action']['id']}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
    inv_after = client.get("/api/inventory").json()
    assert inv_after["summary"] == inv_before["summary"]


def test_qa_regressions_stale_flagged_confirm_negative_values_and_rounding_tolerance(
    client: TestClient,
) -> None:
    """Cover QA-flagged edge cases: stale flagged re-confirm, negative values, and 0.01 tolerance."""
    # 1. Stale double-upload of flagged bill must reject second confirm with 409.
    first_upload = client.post(
        "/api/bills/upload",
        files={"file": ("bill_a.jpg", b"fake-jpeg", "image/jpeg")},
    ).json()
    second_upload = client.post(
        "/api/bills/upload",
        files={"file": ("bill_b.jpg", b"fake-jpeg", "image/jpeg")},
    ).json()
    first_id = first_upload["pending_action"]["id"]
    second_id = second_upload["pending_action"]["id"]

    assert client.post(f"/api/actions/{first_id}/confirm").status_code == 200
    stale_confirm = client.post(f"/api/actions/{second_id}/confirm")
    assert stale_confirm.status_code == 409

    # 2. Negative quantity/unit_price emits invalid_value without misleading line_math_error.
    negative_bill = {
        "vendor_name": "Himalayan Beverage Distributors",
        "bill_number": "BILL-NEG-001",
        "bill_date": "2026-12-16",
        "line_items": [
            {"name": "Frooti Mango Pack", "quantity": -5, "unit_price": 95.0, "printed_line_total": -475.0},
        ],
        "printed_subtotal": 0.0,
        "tax": 0.0,
        "printed_total": 0.0,
    }
    neg_resp = client.post(
        "/api/bills/upload",
        files={"file": ("neg.png", json.dumps(negative_bill).encode("utf-8"), "image/png")},
    ).json()
    neg_types = {i["issue_type"] for i in neg_resp["audit"]["issues"]}
    assert "invalid_value" in neg_types
    assert "line_math_error" not in neg_types

    # 3. Subtotal within 0.01 tolerance (100.31 vs 100.30) does not emit false subtotal_mismatch.
    rounding_bill = {
        "vendor_name": "Himalayan Beverage Distributors",
        "bill_number": "BILL-RND-001",
        "bill_date": "2026-12-16",
        "line_items": [
            {"name": "Item A", "quantity": 3, "unit_price": 33.335, "printed_line_total": 100.01},
            {"name": "Item B", "quantity": 1, "unit_price": 0.1, "printed_line_total": 0.1},
            {"name": "Item C", "quantity": 1, "unit_price": 0.2, "printed_line_total": 0.2},
        ],
        "printed_subtotal": 100.31,
        "tax": 0.0,
        "printed_total": 100.31,
    }
    rnd_resp = client.post(
        "/api/bills/upload",
        files={"file": ("rnd.png", json.dumps(rounding_bill).encode("utf-8"), "image/png")},
    ).json()
    rnd_types = {i["issue_type"] for i in rnd_resp["audit"]["issues"]}
    assert "subtotal_mismatch" not in rnd_types
    assert "total_mismatch" not in rnd_types


def test_duplicate_bill_confirm_strictly_rejected_server_side(client: TestClient) -> None:
    """Attempting to confirm a flagged duplicate bill is strictly rejected with 409 Conflict."""
    primary_resp = client.post(
        "/api/bills/upload",
        files={"file": ("duplicate_cg_bill.jpg", b"fake-jpeg", "image/jpeg")},
    )
    assert primary_resp.status_code == 200
    primary_body = primary_resp.json()
    assert primary_body["audit"]["is_duplicate"] is True
    action_id = primary_body["pending_action"]["id"]

    confirm_resp = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_resp.status_code == 409

    # Fallback duplicate (vendor + date + total, no bill number) is also rejected with 409.
    fallback_resp = client.post(
        "/api/bills/upload",
        files={"file": ("duplicate_no_num_cg.jpg", b"fake-jpeg", "image/jpeg")},
    )
    assert fallback_resp.status_code == 200
    fallback_id = fallback_resp.json()["pending_action"]["id"]
    assert client.post(f"/api/actions/{fallback_id}/confirm").status_code == 409


def test_unmatched_item_add_to_stock_with_price_validation_and_expense_only(
    client: TestClient,
) -> None:
    """Owner can toggle unmatched bill items between Expense Only and Add to Stock (selling_price > 0)."""
    mock_bill = {
        "vendor_name": "Himalayan Beverage Distributors",
        "bill_number": "BILL-HBD-2026-150",
        "bill_date": "2026-12-17",
        "line_items": [
            {
                "name": "Frooti Pack",
                "quantity": 10,
                "unit_price": 95.0,
                "printed_line_total": 950.0,
            },
            {
                "name": "Green Tea Box",
                "quantity": 12,
                "unit_price": 150.0,
                "printed_line_total": 1800.0,
            },
            {
                "name": "Delivery Fuel Surcharge",
                "quantity": 1,
                "unit_price": 200.0,
                "printed_line_total": 200.0,
            },
        ],
        "printed_subtotal": 2950.0,
        "tax": 0.0,
        "printed_total": 2950.0,
    }

    upload_resp = client.post(
        "/api/bills/upload",
        files={"file": ("unmatched_toggle.png", json.dumps(mock_bill).encode("utf-8"), "image/png")},
    )
    assert upload_resp.status_code == 200
    action_id = upload_resp.json()["pending_action"]["id"]

    # Invalid selling_price <= 0 must be rejected without mutating state.
    bad_confirm = client.post(
        f"/api/actions/{action_id}/confirm",
        json={
            "unmatched_decisions": [
                {"name": "Green Tea Box", "action": "add_to_stock", "selling_price": 0},
            ]
        },
    )
    assert bad_confirm.status_code in (400, 422)

    # Confirm with Green Tea Box -> Add to Stock (Rs. 210) and Delivery Fuel Surcharge -> Expense Only.
    ok_confirm = client.post(
        f"/api/actions/{action_id}/confirm",
        json={
            "unmatched_decisions": [
                {
                    "name": "Green Tea Box",
                    "action": "add_to_stock",
                    "selling_price": 210.0,
                    "unit": "box",
                    "category": "Beverages",
                },
                {
                    "name": "Delivery Fuel Surcharge",
                    "action": "expense_only",
                },
            ]
        },
    )
    assert ok_confirm.status_code == 200

    inv_resp = client.get("/api/inventory").json()
    items_by_name = {
        item["name"]: item
        for group in inv_resp["categories"]
        for item in group["items"]
    }
    assert "Green Tea Box" in items_by_name
    assert items_by_name["Green Tea Box"]["quantity"] == 12.0
    assert items_by_name["Green Tea Box"]["unit_cost"] == 150.0
    assert items_by_name["Green Tea Box"]["selling_price"] == 210.0
    assert "Delivery Fuel Surcharge" not in items_by_name
    assert items_by_name["Frooti Pack"]["quantity"] == 58.0  # 48 + 10


def test_delete_confirmed_scanned_bill_reverses_stock_cash_and_loan_readiness(
    client: TestClient,
) -> None:
    """Deleting a confirmed scanned bill atomically reverses stock, cash flow, and loan readiness."""
    inv_before = client.get("/api/inventory").json()
    frooti_before = next(
        item["quantity"]
        for g in inv_before["categories"]
        for item in g["items"]
        if item["name"] == "Frooti Pack"
    )
    tx_before = client.get("/api/transactions").json()
    loan_before = client.get("/api/finance/loan-readiness").json()

    upload_resp = client.post(
        "/api/bills/upload",
        files={"file": ("clean_bill.png", b"fake-png", "image/png")},
    )
    assert upload_resp.status_code == 200
    action_id = upload_resp.json()["pending_action"]["id"]

    confirm_resp = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_resp.status_code == 200

    # Find the newly recorded bill transaction.
    search_resp = client.get("/api/search", params={"q": "BILL-HBD-2026-099"}).json()
    tx_id = search_resp["spaces"]["finance"][0]["id"]

    # Verify stock increased after confirm.
    inv_mid = client.get("/api/inventory").json()
    frooti_mid = next(
        item["quantity"]
        for g in inv_mid["categories"]
        for item in g["items"]
        if item["name"] == "Frooti Pack"
    )
    assert frooti_mid > frooti_before

    # Delete the confirmed scanned bill cleanly.
    del_resp = client.delete(f"/api/transactions/{tx_id}")
    assert del_resp.status_code == 200

    # Stock, cash flow, and loan-readiness report are cleanly reversed.
    inv_after = client.get("/api/inventory").json()
    frooti_after = next(
        item["quantity"]
        for g in inv_after["categories"]
        for item in g["items"]
        if item["name"] == "Frooti Pack"
    )
    assert frooti_after == frooti_before

    tx_after = client.get("/api/transactions").json()
    assert tx_after["summary"] == tx_before["summary"]

    loan_after = client.get("/api/finance/loan-readiness").json()
    assert loan_after["record_hygiene_score"] == loan_before["record_hygiene_score"]





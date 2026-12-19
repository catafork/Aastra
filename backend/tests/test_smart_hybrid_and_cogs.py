"""Tests for Ticket 05 (Smart Hybrid, Undo, Price Recovery, Customer AASTRA) & Ticket 06 (COGS KPIs)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _find_item(client: TestClient, name: str) -> dict:
    inv = client.get("/api/inventory").json()
    for group in inv["categories"]:
        for item in group["items"]:
            if item["name"] == name:
                return item
    raise AssertionError(f"Item {name} not found in inventory")


def test_smart_hybrid_auto_execute_and_atomic_undo_with_double_undo_guard(
    client: TestClient,
) -> None:
    before_inv = _find_item(client, "Frooti Pack")["quantity"]
    before_summary = client.get("/api/transactions").json()["summary"]
    customers_before = client.get("/api/customers").json()["customers"]
    ramesh_before = next(c for c in customers_before if c["name"] == "Ramesh Traders")

    # 1. Clear credit sale auto-executes immediately with undo_action_id
    res = client.post(
        "/api/chat",
        json={"message": "Ramesh Traders bought 10 packs of Frooti on credit"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["auto_executed"] is True
    assert body["pending_action"] is None
    action_id = body["undo_action_id"]
    assert isinstance(action_id, int)

    assert _find_item(client, "Frooti Pack")["quantity"] == before_inv - 10
    after_summary = client.get("/api/transactions").json()["summary"]
    assert after_summary["net_sales_npr"] == before_summary["net_sales_npr"] + 1200.0
    assert after_summary["cost_of_goods_sold_npr"] == before_summary["cost_of_goods_sold_npr"] + 950.0
    assert after_summary["estimated_profit_npr"] == before_summary["estimated_profit_npr"] + 250.0
    # Credit sale does not change cash flow
    assert after_summary["net_cash_flow_npr"] == before_summary["net_cash_flow_npr"]

    # 2. 1-click Undo restores stock, ledger, customer balance, and KPIs atomically
    undo_res = client.post(f"/api/actions/{action_id}/undo")
    assert undo_res.status_code == 200
    assert undo_res.json()["status"] == "undone"
    assert _find_item(client, "Frooti Pack")["quantity"] == before_inv

    restored_summary = client.get("/api/transactions").json()["summary"]
    assert restored_summary["net_sales_npr"] == before_summary["net_sales_npr"]
    assert restored_summary["cost_of_goods_sold_npr"] == before_summary["cost_of_goods_sold_npr"]
    assert restored_summary["estimated_profit_npr"] == before_summary["estimated_profit_npr"]
    assert restored_summary["net_cash_flow_npr"] == before_summary["net_cash_flow_npr"]

    customers_after = client.get("/api/customers").json()["customers"]
    ramesh_after = next(c for c in customers_after if c["name"] == "Ramesh Traders")
    assert ramesh_after["udharo_balance"] == ramesh_before["udharo_balance"]
    assert ramesh_after["total_purchases"] == ramesh_before["total_purchases"]

    # 3. Double-undo is rejected with 409 Conflict
    double_undo = client.post(f"/api/actions/{action_id}/undo")
    assert double_undo.status_code == 409


def test_undo_reverses_payment_and_stock_update(client: TestClient) -> None:
    sita = next(c for c in client.get("/api/customers").json()["customers"] if c["name"] == "Sita Kirana Store")
    orig_due = sita["udharo_balance"]

    pay_res = client.post("/api/chat", json={"message": "Sita Kirana Store paid 450"}).json()
    assert pay_res["auto_executed"] is True
    pay_id = pay_res["undo_action_id"]
    assert client.get(f"/api/customers/{sita['id']}").json()["balance_due"] == orig_due - 450

    assert client.post(f"/api/actions/{pay_id}/undo").status_code == 200
    assert client.get(f"/api/customers/{sita['id']}").json()["balance_due"] == orig_due

    orig_wai = _find_item(client, "Wai Wai Noodles")["quantity"]
    stock_res = client.post("/api/chat", json={"message": "Add 15 packets of Wai Wai Noodles"}).json()
    assert stock_res["auto_executed"] is True
    assert _find_item(client, "Wai Wai Noodles")["quantity"] == orig_wai + 15

    assert client.post(f"/api/actions/{stock_res['undo_action_id']}/undo").status_code == 200
    assert _find_item(client, "Wai Wai Noodles")["quantity"] == orig_wai


def test_price_recovery_multiturn_and_inline_price_never_save_zero(client: TestClient) -> None:
    # 1. Create an unpriced item (Rs. 0 selling price)
    created = client.post(
        "/api/inventory",
        json={"name": "Honey Jar", "quantity": 10, "unit": "jar", "unit_cost": 150, "selling_price": 0},
    )
    assert created.status_code == 201
    before_tx_count = client.get("/api/transactions").json()["summary"]["total_transactions"]

    # First turn pauses and refuses to record Rs. 0 sale
    prompt_res = client.post(
        "/api/chat",
        json={"message": "Nitin bought 2 jars of Honey Jar", "session_id": "price-turn"},
    ).json()
    assert prompt_res["auto_executed"] is False
    assert "price" in prompt_res["reply"].lower()
    assert client.get("/api/transactions").json()["summary"]["total_transactions"] == before_tx_count

    # Reply with selling price completes the sale cleanly
    reply_res = client.post(
        "/api/chat",
        json={"message": "Rs. 250 each", "session_id": "price-turn"},
    ).json()
    assert reply_res["auto_executed"] is True
    assert "500" in reply_res["reply"]
    assert _find_item(client, "Honey Jar")["selling_price"] == 250.0
    assert _find_item(client, "Honey Jar")["quantity"] == 8.0

    # Zero Rs. 0 sales exist anywhere
    txs = client.get("/api/transactions").json()["transactions"]
    assert all(t["total_amount"] > 0 for t in txs)

    # 2. Inline price on unknown item creates it cleanly and records sale in one turn
    inline_res = client.post(
        "/api/chat",
        json={"message": "Nitin bought 4 packets of Momos at Rs. 25 each", "session_id": "inline-1"},
    ).json()
    assert inline_res["auto_executed"] is True
    assert "100" in inline_res["reply"]


def test_customer_scoped_chat_answers_from_live_sqlite_records(client: TestClient) -> None:
    nitin = next(c for c in client.get("/api/customers").json()["customers"] if c["name"] == "Nitin Sharma")
    res = client.post(
        "/api/chat",
        json={
            "message": "What did this customer buy and what should I do next?",
            "session_id": "scoped-1",
            "customer_id": nitin["id"],
        },
    )
    assert res.status_code == 200
    reply = res.json()["reply"]
    assert "Nitin Sharma" in reply
    assert "Biscuits" in reply
    assert "Whole Milk" in reply
    assert "1,900" in reply


def test_cogs_accounting_purchase_vs_expense_and_credit_payment_flow(client: TestClient) -> None:
    base = client.get("/api/transactions").json()["summary"]

    # 1. Stock purchase lowers Cash Flow and raises Inventory Asset Value, NOT Estimated Profit
    frooti = _find_item(client, "Frooti Pack")
    pur = client.post(
        "/api/transactions",
        json={
            "type": "purchase",
            "vendor_or_customer": "Himalayan Beverage Distributors",
            "description": "Restock Frooti",
            "amount": 950.0,
            "payment_status": "paid",
            "inventory_id": frooti["id"],
            "quantity": 10,
            "category_label": "Purchase",
        },
    )
    assert pur.status_code == 201
    after_pur = client.get("/api/transactions").json()["summary"]
    assert after_pur["net_cash_flow_npr"] == base["net_cash_flow_npr"] - 950.0
    assert after_pur["estimated_profit_npr"] == base["estimated_profit_npr"]
    assert after_pur["inventory_asset_value_npr"] == base["inventory_asset_value_npr"] + 950.0

    # 2. Operating expense lowers BOTH Cash Flow and Estimated Profit
    exp = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "vendor_or_customer": "Internet Provider",
            "description": "Monthly wifi",
            "amount": 200.0,
            "payment_status": "paid",
            "category_label": "Expense",
        },
    )
    assert exp.status_code == 201
    after_exp = client.get("/api/transactions").json()["summary"]
    assert after_exp["net_cash_flow_npr"] == after_pur["net_cash_flow_npr"] - 200.0
    assert after_exp["estimated_profit_npr"] == after_pur["estimated_profit_npr"] - 200.0

    # 3. Collecting later credit payment raises Cash Flow and reduces Receivables without double-counting Sales
    sita = next(c for c in client.get("/api/customers").json()["customers"] if c["name"] == "Sita Kirana Store")
    pay = client.post(f"/api/customers/{sita['id']}/payments", json={"amount": 450.0})
    assert pay.status_code == 201
    after_pay = client.get("/api/transactions").json()["summary"]
    assert after_pay["net_cash_flow_npr"] == after_exp["net_cash_flow_npr"] + 450.0
    assert after_pay["receivables_npr"] == after_exp["receivables_npr"] - 450.0
    assert after_pay["net_sales_npr"] == after_exp["net_sales_npr"]
    assert after_pay["estimated_profit_npr"] == after_exp["estimated_profit_npr"]

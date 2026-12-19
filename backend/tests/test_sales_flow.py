from fastapi.testclient import TestClient


def test_customer_bought_dozens(client: TestClient) -> None:
    # Seeded Biscuits has 240 packets at Rs. 25 each; 15 dozens = 180 packets -> Rs. 4,500.
    reply = client.post("/api/chat", json={"message": "Nitin Sharma bought 15 dozens of biscuits"}).json()
    action = reply["pending_action"]
    assert action, reply["reply"]
    assert client.post(f"/api/actions/{action['id']}/confirm").is_success
    items = [i for c in client.get("/api/inventory").json()["categories"] for i in c["items"]]
    assert [i["quantity"] for i in items if i["name"] == "Biscuits"] == [60], action
    sales = client.get("/api/transactions", params={"tx_type": "sale"}).json()["transactions"]
    assert any(s["vendor_or_customer"] == "Nitin Sharma" and s["total_amount"] == 4500 for s in sales)


def test_isolation_replay_and_partial_payment(client: TestClient) -> None:
    from concurrent.futures import ThreadPoolExecutor

    owner = {"x-aastra-workspace": "a" * 64}
    other = {"x-aastra-workspace": "b" * 64}
    assert client.get("/api/inventory", headers=owner).json()["categories"] == []
    assert client.post("/api/demo/reset", headers=owner).status_code == 403

    created = client.post(
        "/api/inventory",
        headers=owner,
        json={
            "name": "Biscuits",
            "sku": "BSC",
            "quantity": 200,
            "unit": "piece",
            "unit_cost": 2,
            "selling_price": 3.25,
        },
    )
    assert created.status_code == 201
    assert client.get("/api/inventory", headers=other).json()["categories"] == []

    def stage(message: str) -> int:
        res = client.post("/api/chat", headers=owner, json={"message": message}).json()
        return int(res["pending_action"]["id"])

    sale_id = stage("Nitin bought 3 biscuits paid 2.50")
    assert client.post(f"/api/actions/{sale_id}/confirm", headers=other).status_code == 404

    def confirm(_: int) -> int:
        return int(client.post(f"/api/actions/{sale_id}/confirm", headers=owner).status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(confirm, (1, 2))) == [200, 409]
    payment_id = stage("Nitin paid 1.01")
    assert client.post(f"/api/actions/{payment_id}/confirm", headers=owner).is_success
    customer = client.get("/api/customers", headers=owner).json()["customers"][0]
    assert customer["udharo_balance"] == 6.24
    assert customer["total_paid"] == 3.51
    assert customer["total_purchases"] == 9.75
    history = client.post(
        "/api/chat", headers=owner, json={"message": "What did Nitin buy?"}
    ).json()
    assert "3 × Biscuits" in history["reply"]
    assert "6.24" in history["reply"]
    assert not history["pending_action"]
    assert client.get("/api/transactions", headers=other).json()["transactions"] == []


def test_ambiguity_missing_price_and_duplicate_guard(client: TestClient) -> None:
    assert client.post(
        "/api/inventory",
        json={"name": "Tea Red", "quantity": 10, "unit_cost": 3.20, "selling_price": 4.45},
    ).status_code == 201
    assert client.post(
        "/api/inventory",
        json={"name": "Tea Green", "quantity": 20, "unit_cost": 4.0, "selling_price": 0.0},
    ).status_code == 201

    for message in ("Nitin bought 2 tea", "Nitin bought 2 tea green", "Nitin bought 2 tea blue"):
        assert not client.post("/api/chat", json={"message": message}).json()["pending_action"]
    sale = client.post("/api/chat", json={"message": "Ramesh Traders bought Tea Red at 2 quantity"}).json()
    assert client.post(f"/api/actions/{sale['pending_action']['id']}/confirm").is_success
    assert (
        client.post("/api/inventory", json={"name": "Tea   RED", "quantity": 10}).status_code == 409
    )
    items = [i for c in client.get("/api/inventory").json()["categories"] for i in c["items"]]
    assert [i["quantity"] for i in items if i["name"] == "Tea Red"] == [8]


def test_concurrent_bill_previews_only_post_once(client: TestClient) -> None:
    import json

    data = json.dumps(
        {
            "vendor_name": "Test Store",
            "bill_number": "TEST-01",
            "bill_date": "2026-12-19",
            "line_items": [
                {
                    "name": "Frooti Pack",
                    "quantity": 3,
                    "unit_price": 2.01,
                    "printed_line_total": 6.03,
                }
            ],
            "printed_total": 6.03,
        }
    ).encode()
    ids = [
        client.post("/api/bills/upload", files={"file": ("scan.jpg", data, "image/jpeg")}).json()[
            "pending_action"
        ]["id"]
        for _ in range(2)
    ]
    assert [client.post(f"/api/actions/{i}/confirm").status_code for i in ids] == [200, 409]


def test_itemized_manual_reversal_and_oversell(client: TestClient) -> None:
    created = client.post(
        "/api/inventory",
        json={"name": "Bulk sugar", "unit": "kg", "quantity": 3.25, "selling_price": 4.20},
    ).json()
    sale = {
        "type": "sale",
        "description": "Bulk sugar",
        "inventory_id": created["id"],
        "quantity": 2.5,
        "amount": 10.50,
        "vendor_or_customer": "Test buyer",
    }
    tx = client.post("/api/transactions", json=sale).json()
    assert tx["items"][0]["quantity"] == 2.5
    assert client.post("/api/transactions", json=sale).status_code == 409
    assert client.delete(f"/api/transactions/{tx['id']}").is_success
    items = [i for c in client.get("/api/inventory").json()["categories"] for i in c["items"]]
    assert [i["quantity"] for i in items if i["name"] == "Bulk sugar"] == [3.25]

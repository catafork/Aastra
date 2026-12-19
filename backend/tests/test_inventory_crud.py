"""End-to-end HTTP tests for Ticket 02: Duplicate-Free Inventory & Full Inline Stock Editing."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient


def _all_items(client: TestClient) -> list[dict[str, object]]:
    data = client.get("/api/inventory").json()
    return [item for group in data["categories"] for item in group["items"]]


def test_duplicate_name_and_sku_rejected_case_insensitively_with_409(client: TestClient) -> None:
    initial_count = len(_all_items(client))

    # Case-insensitive & whitespace variations of existing name ("Biscuits")
    for dup_name in ("biscuits", "  BISCUITS  ", "Biscuits   "):
        resp = client.post(
            "/api/inventory",
            json={
                "name": dup_name,
                "category": "Snacks & Noodles",
                "unit": "packet",
                "quantity": 10,
                "unit_cost": 15,
                "selling_price": 25,
                "reorder_threshold": 5,
            },
        )
        assert resp.status_code == 409, f"Expected 409 for duplicate name {dup_name!r}, got {resp.status_code}"
        body = resp.json()
        assert body["error"] == "conflict_error"
        assert "already exists" in body["detail"].lower()

    # Case-insensitive & whitespace variations of existing SKU ("SNK-001")
    for dup_sku in ("snk-001", "  SNK-001 ", "Snk-001"):
        resp = client.post(
            "/api/inventory",
            json={
                "name": f"Unique Product For {dup_sku.strip()}",
                "sku": dup_sku,
                "category": "Snacks & Noodles",
                "unit": "packet",
                "quantity": 10,
                "unit_cost": 15,
                "selling_price": 25,
                "reorder_threshold": 5,
            },
        )
        assert resp.status_code == 409, f"Expected 409 for duplicate SKU {dup_sku!r}, got {resp.status_code}"
        assert resp.json()["error"] == "conflict_error"

    assert len(_all_items(client)) == initial_count


def test_concurrent_duplicate_creation_only_inserts_once(client: TestClient) -> None:
    payload = {
        "name": "Himalayan Honey Jar",
        "sku": "HNY-001",
        "category": "Groceries & Essentials",
        "unit": "jar",
        "quantity": 15,
        "unit_cost": 350,
        "selling_price": 450,
        "reorder_threshold": 5,
    }

    def attempt(_: int) -> int:
        return int(client.post("/api/inventory", json=payload).status_code)

    with ThreadPoolExecutor(max_workers=3) as pool:
        statuses = sorted(pool.map(attempt, range(3)))

    assert statuses == [201, 409, 409]
    matching = [i for i in _all_items(client) if i["name"] == "Himalayan Honey Jar"]
    assert len(matching) == 1


def test_full_create_and_inline_edit_persists_all_fields_and_preserves_uniqueness(
    client: TestClient,
) -> None:
    create_resp = client.post(
        "/api/inventory",
        json={
            "name": "Organic Green Tea",
            "sku": "TEA-101",
            "category": "Beverages",
            "unit": "box",
            "quantity": 25,
            "unit_cost": 180.5,
            "selling_price": 240.0,
            "reorder_threshold": 8,
            "supplier_name": "Ilam Tea Growers",
            "supplier_contact": "+977-9801002233",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    item_id = created["id"]
    assert created["name"] == "Organic Green Tea"
    assert created["sku"] == "TEA-101"
    assert created["category"] == "Beverages"
    assert created["unit"] == "box"
    assert created["quantity"] == 25.0
    assert created["unit_cost"] == 180.5
    assert created["selling_price"] == 240.0
    assert created["reorder_threshold"] == 8.0

    # Edit every single field inline
    patch_resp = client.patch(
        f"/api/inventory/{item_id}",
        json={
            "name": "Ilam Organic Green Tea",
            "sku": "TEA-202",
            "category": "Specialty Drinks",
            "unit": "packet",
            "quantity": 40,
            "unit_cost": 195.0,
            "selling_price": 260.0,
            "reorder_threshold": 12,
            "supplier_name": "Ilam Estate Direct",
            "supplier_contact": "+977-9801998877",
        },
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["name"] == "Ilam Organic Green Tea"
    assert updated["sku"] == "TEA-202"
    assert updated["category"] == "Specialty Drinks"
    assert updated["unit"] == "packet"
    assert updated["quantity"] == 40.0
    assert updated["unit_cost"] == 195.0
    assert updated["selling_price"] == 260.0
    assert updated["reorder_threshold"] == 12.0
    assert updated["supplier_name"] == "Ilam Estate Direct"
    assert updated["supplier_contact"] == "+977-9801998877"

    # Confirm persisted in GET /api/inventory
    persisted = next(i for i in _all_items(client) if i["id"] == item_id)
    assert persisted["sku"] == "TEA-202"
    assert persisted["name"] == "Ilam Organic Green Tea"
    assert persisted["unit"] == "packet"
    assert persisted["unit_cost"] == 195.0
    assert persisted["selling_price"] == 260.0
    assert persisted["reorder_threshold"] == 12.0

    # Renaming to an existing item's name (case-insensitively) -> 409 Conflict
    dup_rename = client.patch(f"/api/inventory/{item_id}", json={"name": "  whole milk  "})
    assert dup_rename.status_code == 409

    # Changing SKU to an existing item's SKU (case-insensitively) -> 409 Conflict
    dup_sku = client.patch(f"/api/inventory/{item_id}", json={"sku": "dry-001"})
    assert dup_sku.status_code == 409

    # Keeping same item's own name/SKU with different casing succeeds
    self_edit = client.patch(
        f"/api/inventory/{item_id}",
        json={"name": "ilam organic green tea", "sku": "tea-202"},
    )
    assert self_edit.status_code == 200
    assert self_edit.json()["sku"] == "TEA-202"


def test_invalid_inventory_inputs_are_rejected_with_422(client: TestClient) -> None:
    # Blank name and malformed short/punctuation SKU on create
    assert client.post("/api/inventory", json={"name": "   ", "quantity": 5}).status_code == 422
    assert (
        client.post("/api/inventory", json={"name": "Short SKU Item", "sku": "a"}).status_code
        == 422
    )
    assert (
        client.post("/api/inventory", json={"name": "Bad SKU Item", "sku": "!!!"}).status_code
        == 422
    )
    # Negative quantity / cost / price / reorder threshold on create
    assert (
        client.post("/api/inventory", json={"name": "Bad Qty", "quantity": -1}).status_code == 422
    )
    assert (
        client.post("/api/inventory", json={"name": "Bad Cost", "unit_cost": -5}).status_code == 422
    )
    assert (
        client.post("/api/inventory", json={"name": "Bad Price", "selling_price": -10}).status_code
        == 422
    )
    assert (
        client.post(
            "/api/inventory", json={"name": "Bad Threshold", "reorder_threshold": -2}
        ).status_code
        == 422
    )

    biscuits = next(i for i in _all_items(client) if i["name"] == "Biscuits")
    item_id = biscuits["id"]

    # Blank name, blank unit, blank category, blank SKU, and negative values on PATCH
    assert client.patch(f"/api/inventory/{item_id}", json={"name": "   "}).status_code == 422
    assert client.patch(f"/api/inventory/{item_id}", json={"unit": "  "}).status_code == 422
    assert client.patch(f"/api/inventory/{item_id}", json={"category": "  "}).status_code == 422
    assert client.patch(f"/api/inventory/{item_id}", json={"sku": "  "}).status_code == 422
    assert client.patch(f"/api/inventory/{item_id}", json={"quantity": -3}).status_code == 422
    assert client.patch(f"/api/inventory/{item_id}", json={"unit_cost": -1}).status_code == 422
    assert client.patch(f"/api/inventory/{item_id}", json={"selling_price": -1}).status_code == 422
    assert (
        client.patch(f"/api/inventory/{item_id}", json={"reorder_threshold": -1}).status_code == 422
    )


def test_low_stock_alert_lifecycle_on_create_drop_and_restock(client: TestClient) -> None:
    # 1. Create a healthy item above threshold -> no low-stock alert for it
    created = client.post(
        "/api/inventory",
        json={
            "name": "Mustard Oil 1L",
            "sku": "OIL-009",
            "category": "Groceries & Essentials",
            "unit": "liter",
            "quantity": 20,
            "unit_cost": 260,
            "selling_price": 310,
            "reorder_threshold": 10,
        },
    ).json()
    item_id = created["id"]
    assert created["is_low_stock"] is False

    alerts = client.get("/api/alerts").json()["alerts"]
    assert not any("Mustard Oil 1L" in a["message"] for a in alerts)

    # 2. Drop quantity to threshold (10 <= 10) -> automatically creates active low-stock Alert
    dropped = client.patch(f"/api/inventory/{item_id}", json={"quantity": 10}).json()
    assert dropped["is_low_stock"] is True

    alerts_after_drop = client.get("/api/alerts").json()["alerts"]
    assert any(
        a["alert_type"] == "low_stock" and "Mustard Oil 1L" in a["message"]
        for a in alerts_after_drop
    )

    # 3. Restock above threshold (10 -> 25) -> automatically resolves the low-stock Alert
    restocked = client.patch(f"/api/inventory/{item_id}", json={"quantity": 25}).json()
    assert restocked["is_low_stock"] is False

    alerts_after_restock = client.get("/api/alerts").json()["alerts"]
    assert not any(
        a["alert_type"] == "low_stock" and "Mustard Oil 1L" in a["message"]
        for a in alerts_after_restock
    )

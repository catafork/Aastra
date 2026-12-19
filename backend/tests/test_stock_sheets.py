"""End-to-end tests for Ticket 05: Messy Stock Sheet Importer (.csv and .xlsx)."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

from fastapi.testclient import TestClient


def _build_minimal_xlsx(rows: list[list[object]]) -> bytes:
    """Create a valid minimal .xlsx workbook in memory using only Python stdlib."""
    shared_strings: list[str] = []
    shared_index: dict[str, int] = {}

    def _col_letter(col_idx: int) -> str:
        result = ""
        n = col_idx
        while n > 0:
            n, rem = divmod(n - 1, 26)
            result = chr(65 + rem) + result
        return result

    sheet_rows_xml: list[str] = []
    for row_idx, row in enumerate(rows, start=1):
        cells_xml: list[str] = []
        for col_idx, val in enumerate(row, start=1):
            if val is None or val == "":
                continue
            ref = f"{_col_letter(col_idx)}{row_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                text = str(val)
                if text not in shared_index:
                    shared_index[text] = len(shared_strings)
                    shared_strings.append(text)
                cells_xml.append(f'<c r="{ref}" t="s"><v>{shared_index[text]}</v></c>')
        sheet_rows_xml.append(f'<row r="{row_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        "</worksheet>"
    )
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">'
        + "".join(f"<si><t>{escape(s)}</t></si>" for s in shared_strings)
        + "</sst>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Stock" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
        'Target="sharedStrings.xml"/>'
        "</Relationships>"
    )
    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        "</Types>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
    return buf.getvalue()


def test_messy_csv_upload_cleans_and_stages_update_and_new_item(client: TestClient) -> None:
    """Messy CSV with inconsistent headers, blank rows, and unit/currency strings stages 1 bulk action."""
    csv_content = (
        "\n"
        "  Item Name  ,  Stock Qty  ,  Cost Price ,  MRP (Rs.) , Category , Supplier \n"
        " , , , , , \n"
        "Frooti Mango Pack, 65 packs, Rs. 95, Rs. 120, Beverages, Himalayan Beverage Distributors\n"
        "Wai Wai Chicken Carton, 50 pcs, NPR 420, Rs. 500, Noodles & Snacks, CG Foods Nepal\n"
        "\n"
    ).encode("utf-8-sig")

    resp = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("messy_stock.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["filename"] == "messy_stock.csv"
    assert body["file_type"] == "csv"
    assert body["hud_state"] == "awaiting_confirmation"
    assert "**" not in body["tts_text"]
    assert "rupees" in body["tts_text"].lower() or "item" in body["tts_text"].lower()

    summary = body["summary"]
    assert summary["valid_rows"] == 2
    assert summary["update_count"] == 1
    assert summary["new_item_count"] == 1
    assert summary["flagged_count"] == 0
    assert summary["blank_rows_skipped"] >= 1

    assert len(body["updates"]) == 1
    upd = body["updates"][0]
    assert upd["name"] == "Frooti Mango Pack"
    assert upd["quantity_before"] == 48.0
    assert upd["quantity_after"] == 65.0
    assert upd["quantity_delta"] == 17.0

    assert len(body["new_items"]) == 1
    new_item = body["new_items"][0]
    assert new_item["name"] == "Wai Wai Chicken Carton"
    assert new_item["quantity"] == 50.0
    assert new_item["unit"] == "pcs"
    assert new_item["unit_cost"] == 420.0
    assert new_item["selling_price"] == 500.0
    assert new_item["category"] == "Noodles & Snacks"

    action = body["pending_action"]
    assert action is not None
    assert action["action_type"] == "bulk_update_stock"
    assert action["status"] == "pending"
    assert action["diff_preview"]["update_count"] == 1
    assert action["diff_preview"]["new_item_count"] == 1

    # Before confirmation, inventory must remain untouched (still 10 items, Frooti still 48).
    inv_before = client.get("/api/inventory").json()
    assert inv_before["summary"]["total_items"] == 10


def test_messy_xlsx_upload_with_banner_audit_errors_and_duplicates(client: TestClient) -> None:
    """Messy .xlsx with title banner, invalid rows, and duplicates flags broken rows and excludes them."""
    xlsx_bytes = _build_minimal_xlsx(
        [
            ["AASTRA Factory Monthly Stock Count - Dec 2026"],
            [],
            ["SKU", "Product Name", "Qty", "Unit Cost", "Selling Price", "Reorder Level", "Category"],
            ["BEV-001", "Frooti Mango Pack", "80 packs", "Rs. 95", "Rs. 120", 20, "Beverages"],
            ["", "Frooti Mango Pack", "90 packs", "Rs. 95", "Rs. 120", 20, "Beverages"],  # duplicate of row 4
            ["", "", "30 pcs", "Rs. 50", "Rs. 70", 10, "Snacks"],  # missing name
            ["", "Bad Neg Item", "-5 pcs", "Rs. 50", "Rs. 70", 10, "Snacks"],  # negative qty
            ["", "Bad Price Item", "15 pcs", "abc", "Rs. 70", 10, "Snacks"],  # invalid cost
            ["", "Bad Sell Price", "15 pcs", "Rs. 50", "-10", 10, "Snacks"],  # negative selling price
            ["", "Real Juice Apple 1L", "8 cartons", "NPR 1,100", "Rs. 1,350", 12, "Beverages"],  # valid NEW_ITEM (low stock!)
            ["", "real juice apple 1l", "10 cartons", "NPR 1,100", "Rs. 1,350", 12, "Beverages"],  # duplicate new item
        ]
    )

    resp = client.post(
        "/api/inventory/upload-sheet",
        files={
            "file": (
                "factory_count.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["file_type"] == "xlsx"
    assert body["hud_state"] == "awaiting_confirmation"
    assert body["summary"]["valid_rows"] == 2
    assert body["summary"]["update_count"] == 1
    assert body["summary"]["new_item_count"] == 1
    assert body["summary"]["flagged_count"] == 6

    flagged_by_row = {row["row_number"]: row for row in body["flagged_rows"]}
    assert "duplicate_row" in flagged_by_row[5]["issue_types"]
    assert "missing_name" in flagged_by_row[6]["issue_types"]
    assert "negative_quantity" in flagged_by_row[7]["issue_types"]
    assert "invalid_price" in flagged_by_row[8]["issue_types"]
    assert "negative_price" in flagged_by_row[9]["issue_types"]
    assert "duplicate_row" in flagged_by_row[11]["issue_types"]

    # Confirm 1-click bulk update and verify atomic DB update + alert refresh.
    action_id = body["pending_action"]["id"]
    confirm_resp = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm_resp.status_code == 200
    confirm_body = confirm_resp.json()
    assert confirm_body["status"] == "confirmed"
    assert confirm_body["hud_state"] == "success"
    assert confirm_body["dashboard_state"] is not None
    assert confirm_body["dashboard_state"]["inventory_summary"]["total_items"] == 11

    # Verify Frooti updated to 80 and Real Juice Apple 1L added at 8 (below reorder 12 -> low-stock alert).
    inv_resp = client.get("/api/inventory").json()
    all_items = [item for cat in inv_resp["categories"] for item in cat["items"]]
    by_name = {item["name"]: item for item in all_items}
    assert by_name["Frooti Mango Pack"]["quantity"] == 80.0
    assert by_name["Real Juice Apple 1L"]["quantity"] == 8.0
    assert by_name["Real Juice Apple 1L"]["unit_cost"] == 1100.0
    assert by_name["Real Juice Apple 1L"]["selling_price"] == 1350.0
    assert by_name["Real Juice Apple 1L"]["is_low_stock"] is True

    alert_messages = [a["message"] for a in confirm_body["dashboard_state"]["active_alerts"]]
    assert any("Real Juice Apple 1L" in msg for msg in alert_messages)


def test_bulk_stock_confirm_resolves_restocked_low_stock_alert(client: TestClient) -> None:
    """Restocking a seeded low-stock item via Stock Sheet resolves its low-stock alert on confirm."""
    # Seeded low-stock item: "Lays Classic Salted Box" (qty 15, reorder_threshold 15)
    alerts_before = client.get("/api/alerts").json()["alerts"]
    assert any("Lays Classic Salted Box" in a["message"] for a in alerts_before)

    csv_content = (
        b"Item Name,Quantity\n"
        b"Lays Classic Salted Box, 40 boxes\n"
    )

    upload = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("restock.csv", csv_content, "text/csv")},
    )
    assert upload.status_code == 200
    assert upload.json()["summary"]["update_count"] == 1
    assert upload.json()["summary"]["new_item_count"] == 0
    action_id = upload.json()["pending_action"]["id"]

    confirm = client.post(f"/api/actions/{action_id}/confirm")
    assert confirm.status_code == 200
    active_alerts = confirm.json()["dashboard_state"]["active_alerts"]
    assert not any("Lays Classic Salted Box" in a["message"] for a in active_alerts)


def test_bulk_stock_cancel_leaves_inventory_untouched(client: TestClient) -> None:
    """Cancelling a staged bulk_update_stock action leaves all Inventory Items unchanged."""
    csv_content = (
        b"Item Name,Quantity,Selling Price\n"
        b"Frooti Mango Pack, 999 packs, Rs. 150\n"
        b"Cancelled New Item, 20 pcs, Rs. 80\n"
    )

    upload = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("cancel_me.csv", csv_content, "text/csv")},
    )
    assert upload.status_code == 200
    action_id = upload.json()["pending_action"]["id"]

    cancel = client.post(f"/api/actions/{action_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"

    inv = client.get("/api/inventory").json()
    assert inv["summary"]["total_items"] == 10
    all_items = [item for cat in inv["categories"] for item in cat["items"]]
    frooti = next(i for i in all_items if i["name"] == "Frooti Mango Pack")
    assert frooti["quantity"] == 48.0


def test_all_invalid_sheet_does_not_stage_action_and_rejects_bad_files(client: TestClient) -> None:
    """A sheet with zero valid rows stages no Pending Action; bad/corrupt files return structured 400."""
    all_bad_csv = (
        b"Item Name,Qty,Price\n"
        b",10,Rs. 50\n"
        b"Broken Item,-5,Rs. 50\n"
        b"NaN Item,NaN,Rs. 50\n"
    )
    resp = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("all_bad.csv", all_bad_csv, "text/csv")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"]["valid_rows"] == 0
    assert body["summary"]["flagged_count"] == 3
    assert body["pending_action"] is None
    assert body["hud_state"] == "alert"

    # Unsupported extension -> structured 400
    bad_ext = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["hud_state"] == "alert"

    # Corrupt .xlsx -> structured 400
    corrupt_xlsx = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("corrupt.xlsx", b"not-a-zip-file", "application/octet-stream")},
    )
    assert corrupt_xlsx.status_code == 400
    assert corrupt_xlsx.json()["hud_state"] == "alert"


def test_nepal_lakh_commas_units_column_slash_unit_and_sku_mismatch(client: TestClient) -> None:
    """Handles Nepal lakh commas, separate Units column, slash units, and SKU/name conflicts."""
    quoted_csv = (
        b"SKU,Item,Stock,Units,Cost,Price\n"
        b',Bulk Sugar Sack,"1,00,000",packs,"Rs. 1,25,000","NPR 1,40,000.50"\n'
        b",Masala Box,10 pcs/box,,Rs. 500,Rs. 650\n"
        b"BEV-001,Lays Classic Salted Box,20,packs,Rs. 95,Rs. 120\n"
        b"BEV-001,Sprite 2L,30,bottles,Rs. 150,Rs. 180\n"
    )
    resp = client.post(
        "/api/inventory/upload-sheet",
        files={"file": ("nepal_edge_cases.csv", quoted_csv, "text/csv")},
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["detected_headers"]["quantity"] == "Stock"
    assert body["detected_headers"]["unit"] == "Units"
    assert body["summary"]["new_item_count"] == 2
    assert body["summary"]["flagged_count"] == 2

    new_by_name = {item["name"]: item for item in body["new_items"]}
    assert new_by_name["Bulk Sugar Sack"]["quantity"] == 100000.0
    assert new_by_name["Bulk Sugar Sack"]["unit"] == "packs"
    assert new_by_name["Bulk Sugar Sack"]["unit_cost"] == 125000.0
    assert new_by_name["Bulk Sugar Sack"]["selling_price"] == 140000.5

    assert new_by_name["Masala Box"]["quantity"] == 10.0
    assert new_by_name["Masala Box"]["unit"] == "pcs/box"

    flagged_by_row = {row["row_number"]: row for row in body["flagged_rows"]}
    assert "sku_name_mismatch" in flagged_by_row[4]["issue_types"]
    assert "sku_name_mismatch" in flagged_by_row[5]["issue_types"]



"""Messy Stock Sheet Importer (.csv & .xlsx), deterministic row auditor, and bulk preview."""

from __future__ import annotations

import csv
import io
import math
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException

from aastra.db import db_session
from aastra.formatting import sanitize_tts
from aastra.schemas import (
    HudState,
    StockSheetFileType,
    StockSheetFlaggedRow,
    StockSheetIssueType,
    StockSheetNewItemPreview,
    StockSheetSummary,
    StockSheetUpdatePreview,
    StockSheetUploadResponse,
)
from aastra.services.actions import stage_pending_action

ALLOWED_SHEET_EXTENSIONS: frozenset[str] = frozenset({".csv", ".xlsx"})
DEFAULT_CATEGORY = "General"
DEFAULT_UNIT = "units"
DEFAULT_REORDER_THRESHOLD = 10.0

# Canonical column name -> normalized alias set
HEADER_ALIASES: dict[str, frozenset[str]] = {
    "name": frozenset(
        {
            "name",
            "item",
            "item name",
            "itemname",
            "product",
            "product name",
            "productname",
            "stock item",
            "description",
            "particulars",
            "material",
            "material name",
        }
    ),
    "sku": frozenset(
        {
            "sku",
            "sku code",
            "item code",
            "code",
            "product code",
            "part number",
            "part no",
        }
    ),
    "category": frozenset(
        {
            "category",
            "cat",
            "group",
            "item group",
            "type",
            "department",
            "section",
        }
    ),
    "quantity": frozenset(
        {
            "quantity",
            "qty",
            "stock",
            "stock qty",
            "stock quantity",
            "count",
            "on hand",
            "qty on hand",
            "available",
            "available qty",
            "balance",
            "closing stock",
            "units in stock",
            "stock units",
        }
    ),
    "unit": frozenset(
        {
            "unit",
            "units",
            "uom",
            "unit of measure",
            "measure",
            "pack unit",
        }
    ),
    "reorder_threshold": frozenset(
        {
            "reorder threshold",
            "reorder",
            "reorder level",
            "reorder point",
            "min stock",
            "min qty",
            "minimum stock",
            "threshold",
        }
    ),
    "unit_cost": frozenset(
        {
            "unit cost",
            "cost",
            "cost price",
            "purchase price",
            "buying price",
            "cp",
            "buy price",
            "wholesale price",
            "cost rs",
            "cost npr",
        }
    ),
    "selling_price": frozenset(
        {
            "selling price",
            "sell price",
            "price",
            "mrp",
            "mrp rs",
            "mrp npr",
            "sp",
            "retail price",
            "sale price",
            "unit price",
            "rate",
            "rate rs",
            "price rs",
            "price npr",
        }
    ),
    "supplier_name": frozenset(
        {
            "supplier",
            "supplier name",
            "vendor",
            "vendor name",
            "distributor",
        }
    ),
    "supplier_contact": frozenset(
        {
            "supplier contact",
            "contact",
            "supplier phone",
            "vendor phone",
            "phone",
            "mobile",
        }
    ),
}

_COMMA_NUM_PATTERN = r"(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d+)"
_QTY_RE = re.compile(
    rf"^\s*(?P<num>[+-]?(?:{_COMMA_NUM_PATTERN}(?:\.\d+)?|\.\d+))\s*(?P<unit>[a-zA-Z][a-zA-Z0-9 ._/-]*)?\s*$"
)
_CURRENCY_PREFIX_RE = re.compile(r"^(?:npr|rs\.?|रु\.?|₹)\s*", re.IGNORECASE)
_CURRENCY_SUFFIX_RE = re.compile(r"(?:\s*(?:/-|npr|rs\.?|rupees?))$", re.IGNORECASE)
_NUMBER_RE = re.compile(rf"^[+-]?(?:{_COMMA_NUM_PATTERN}(?:\.\d+)?|\.\d+)$")
_CELL_COL_RE = re.compile(r"^([A-Za-z]+)")


def _normalize_header_token(header: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", header.strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_key(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _clean_text(value: str | None) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", value.strip())


def _canonical_field_for_header(header: str) -> str | None:
    token = _normalize_header_token(header)
    if not token:
        return None
    for canonical, aliases in HEADER_ALIASES.items():
        if token in aliases:
            return canonical
    return None


def _col_letters_to_index(letters: str) -> int:
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _parse_csv_rows(file_bytes: bytes) -> list[tuple[int, list[str]]]:
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = file_bytes.decode("latin-1")

    reader = csv.reader(io.StringIO(text, newline=""))
    rows: list[tuple[int, list[str]]] = []
    for row_idx, row in enumerate(reader, start=1):
        rows.append((row_idx, [cell.strip() for cell in row]))
    return rows


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _resolve_first_sheet_path(zf: zipfile.ZipFile) -> str:
    default_path = "xl/worksheets/sheet1.xml"
    names = set(zf.namelist())
    if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
        if default_path in names:
            return default_path
        for name in sorted(names):
            if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                return name
        raise HTTPException(
            status_code=400,
            detail="Uploaded .xlsx file does not contain any readable worksheet.",
        )

    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
    rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))

    rel_map: dict[str, str] = {}
    for rel in rels_root:
        if _local_tag(rel.tag) == "Relationship":
            rel_id = rel.attrib.get("Id", "")
            target = rel.attrib.get("Target", "")
            if rel_id and target:
                rel_map[rel_id] = target

    for elem in wb_root.iter():
        if _local_tag(elem.tag) == "sheet":
            rid = ""
            for attr_key, attr_val in elem.attrib.items():
                if attr_key.endswith("}id") or attr_key == "r:id":
                    rid = str(attr_val)
                    break
            sheet_target = rel_map.get(rid)
            if sheet_target:
                normalized = sheet_target.lstrip("/")
                if not normalized.startswith("xl/"):
                    normalized = f"xl/{normalized}"
                if normalized in names:
                    return normalized
            break

    if default_path in names:
        return default_path
    raise HTTPException(
        status_code=400,
        detail="Uploaded .xlsx file does not contain a readable worksheet.",
    )


def _parse_xlsx_rows(file_bytes: bytes) -> list[tuple[int, list[str]]]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise HTTPException(
            status_code=400,
            detail="Could not read the uploaded .xlsx file. Please upload a valid Excel workbook.",
        ) from exc

    with zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            try:
                sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sst_root:
                    if _local_tag(si.tag) != "si":
                        continue
                    parts = [
                        elem.text or ""
                        for elem in si.iter()
                        if _local_tag(elem.tag) == "t"
                    ]
                    shared_strings.append("".join(parts))
            except ET.ParseError as exc:
                raise HTTPException(
                    status_code=400,
                    detail="Uploaded .xlsx file has corrupted shared strings XML.",
                ) from exc

        sheet_path = _resolve_first_sheet_path(zf)
        try:
            sheet_root = ET.fromstring(zf.read(sheet_path))
        except ET.ParseError as exc:
            raise HTTPException(
                status_code=400,
                detail="Uploaded .xlsx file has corrupted worksheet XML.",
            ) from exc

    rows: list[tuple[int, list[str]]] = []
    fallback_row_num = 0
    for elem in sheet_root.iter():
        if _local_tag(elem.tag) != "row":
            continue
        fallback_row_num += 1
        raw_r = elem.attrib.get("r", "")
        row_num = int(raw_r) if raw_r.isdigit() else fallback_row_num

        cell_map: dict[int, str] = {}
        next_col = 0
        for cell in elem:
            if _local_tag(cell.tag) != "c":
                continue
            ref = cell.attrib.get("r", "")
            col_match = _CELL_COL_RE.match(ref)
            if col_match:
                col_idx = _col_letters_to_index(col_match.group(1))
            else:
                col_idx = next_col
            next_col = col_idx + 1

            cell_type = cell.attrib.get("t", "")
            value_text = ""
            if cell_type == "inlineStr":
                parts = [
                    child.text or ""
                    for child in cell.iter()
                    if _local_tag(child.tag) == "t"
                ]
                value_text = "".join(parts)
            else:
                v_elem = next((c for c in cell if _local_tag(c.tag) == "v"), None)
                raw_val = (v_elem.text or "").strip() if v_elem is not None else ""
                if cell_type == "s":
                    if raw_val.isdigit():
                        s_idx = int(raw_val)
                        value_text = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                elif cell_type == "b":
                    value_text = "TRUE" if raw_val == "1" else "FALSE"
                else:
                    value_text = raw_val

            cell_map[col_idx] = value_text.strip()

        if cell_map:
            max_col = max(cell_map.keys())
            row_values = [cell_map.get(i, "") for i in range(max_col + 1)]
        else:
            row_values = []
        rows.append((row_num, row_values))

    return rows


QtyParseError = Literal["missing", "invalid", "negative"]
OptionalNumParseError = Literal["empty", "invalid", "negative"]


def _parse_quantity_and_unit(raw: str) -> tuple[float | None, str | None, QtyParseError | None]:
    """Parse quantity strings like '50 pcs', '1,200', '-5 packs'.

    Returns (quantity_or_none, extracted_unit_or_none, error_kind_or_none).
    """
    cleaned = _clean_text(raw)
    if not cleaned:
        return None, None, "missing"

    match = _QTY_RE.match(cleaned)
    if not match:
        return None, None, "invalid"

    num_str = match.group("num").replace(",", "")
    try:
        qty = float(num_str)
    except ValueError:
        return None, None, "invalid"

    if not math.isfinite(qty):
        return None, None, "invalid"

    unit_raw = match.group("unit")
    unit = _clean_text(unit_raw).lower() if unit_raw else None
    if qty < 0:
        return qty, unit, "negative"
    return round(qty, 2), unit, None


def _parse_currency_value(raw: str) -> tuple[float | None, OptionalNumParseError | None]:
    """Parse NPR currency strings like 'Rs. 120', 'NPR 1,250.50', '95/-'.

    Returns (value_or_none, error_kind_or_none).
    """
    cleaned = _clean_text(raw)
    if not cleaned:
        return None, "empty"

    stripped = _CURRENCY_PREFIX_RE.sub("", cleaned)
    stripped = _CURRENCY_SUFFIX_RE.sub("", stripped).strip()
    if not _NUMBER_RE.match(stripped):
        return None, "invalid"

    try:
        val = float(stripped.replace(",", ""))
    except ValueError:
        return None, "invalid"

    if not math.isfinite(val):
        return None, "invalid"
    if val < 0:
        return val, "negative"
    return round(val, 2), None


def _parse_non_negative_number(raw: str) -> tuple[float | None, OptionalNumParseError | None]:
    """Parse optional non-negative numeric fields like reorder_threshold."""
    cleaned = _clean_text(raw)
    if not cleaned:
        return None, "empty"

    qty, _unit, err = _parse_quantity_and_unit(cleaned)
    if err == "missing":
        return None, "empty"
    if err == "invalid" or qty is None:
        return None, "invalid"
    if err == "negative":
        return qty, "negative"
    return qty, None


def _audit_optional_price(
    raw_value: str,
    *,
    label: str,
    row_number: int,
    issue_types: list[StockSheetIssueType],
    reasons: list[str],
) -> float | None:
    val, err = _parse_currency_value(raw_value)
    if err == "invalid":
        if "invalid_price" not in issue_types:
            issue_types.append("invalid_price")
        reasons.append(
            f"Row {row_number}: {label} '{raw_value.strip()}' is not a valid NPR amount."
        )
    elif err == "negative":
        if "negative_price" not in issue_types:
            issue_types.append("negative_price")
        reasons.append(f"Row {row_number}: {label} '{raw_value.strip()}' cannot be negative.")
    return val


def _generate_unique_sku(existing_skus: set[str], category: str) -> str:
    prefix = re.sub(r"[^A-Za-z]", "", category).upper()[:3] or "IMP"
    counter = 1
    while True:
        candidate = f"{prefix}-{counter:03d}"
        if candidate.lower() not in existing_skus:
            existing_skus.add(candidate.lower())
            return candidate
        counter += 1


def _detect_header_row(
    raw_rows: list[tuple[int, list[str]]],
) -> tuple[int, dict[str, int], dict[str, str]]:
    """Locate the header row (even after leading blank rows or a title banner)."""
    best_idx = -1
    best_col_map: dict[str, int] = {}
    best_detected: dict[str, str] = {}

    for idx, (_row_num, cells) in enumerate(raw_rows[:15]):
        if not any(cell.strip() for cell in cells):
            continue
        col_map: dict[str, int] = {}
        detected: dict[str, str] = {}
        for col_idx, cell in enumerate(cells):
            canonical = _canonical_field_for_header(cell)
            if canonical and canonical not in col_map:
                col_map[canonical] = col_idx
                detected[canonical] = cell.strip()
        if len(col_map) >= 2 and ("name" in col_map or "sku" in col_map):
            return idx, col_map, detected
        if len(col_map) > len(best_col_map):
            best_idx = idx
            best_col_map = col_map
            best_detected = detected

    if best_idx >= 0 and ("name" in best_col_map or "sku" in best_col_map):
        return best_idx, best_col_map, best_detected

    raise HTTPException(
        status_code=400,
        detail=(
            "Could not find recognizable column headers (such as Item Name and Quantity) "
            "in the uploaded stock sheet."
        ),
    )


def _validate_sheet_upload(file_bytes: bytes, filename: str) -> StockSheetFileType:
    if not file_bytes:
        raise HTTPException(
            status_code=400,
            detail="Uploaded stock sheet is empty. Please upload a .csv or .xlsx file.",
        )

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_SHEET_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported file type for stock sheet upload. "
                "Please upload a .csv or .xlsx spreadsheet."
            ),
        )
    return "csv" if ext == ".csv" else "xlsx"


def process_stock_sheet_upload(
    db_path: Path,
    *,
    file_bytes: bytes,
    filename: str,
) -> StockSheetUploadResponse:
    """Clean, audit, and stage a messy .csv or .xlsx Stock Sheet as one bulk Pending Action."""
    safe_filename = Path(filename or "stock_sheet.csv").name
    file_type = _validate_sheet_upload(file_bytes, safe_filename)

    raw_rows = _parse_csv_rows(file_bytes) if file_type == "csv" else _parse_xlsx_rows(file_bytes)
    if not raw_rows:
        raise HTTPException(
            status_code=400,
            detail="Uploaded stock sheet contains no rows.",
        )

    header_idx, col_map, detected_headers = _detect_header_row(raw_rows)
    header_cells = raw_rows[header_idx][1]
    data_rows = raw_rows[header_idx + 1 :]

    with db_session(db_path) as conn:
        inv_rows = conn.execute(
            """
            SELECT id, sku, name, category, quantity, unit, reorder_threshold,
                   unit_cost, selling_price, supplier_name, supplier_contact
            FROM inventory
            ORDER BY id ASC
            """
        ).fetchall()

    by_sku: dict[str, sqlite3.Row] = {_normalize_key(str(r["sku"])): r for r in inv_rows}
    by_name: dict[str, sqlite3.Row] = {_normalize_key(str(r["name"])): r for r in inv_rows}
    existing_skus: set[str] = {str(r["sku"]).lower() for r in inv_rows}

    blank_rows_skipped = sum(
        1 for _rn, cells in raw_rows[:header_idx] if not any(c.strip() for c in cells)
    )
    total_data_rows = 0
    updates: list[StockSheetUpdatePreview] = []
    new_items: list[StockSheetNewItemPreview] = []
    flagged_rows: list[StockSheetFlaggedRow] = []

    seen_existing_ids: dict[int, int] = {}
    seen_names: dict[str, int] = {}
    seen_skus: dict[str, int] = {}

    def _cell(cells: list[str], field: str) -> str:
        idx = col_map.get(field)
        if idx is None or idx >= len(cells):
            return ""
        return cells[idx]

    for row_number, cells in data_rows:
        if not any(cell.strip() for cell in cells):
            blank_rows_skipped += 1
            continue

        total_data_rows += 1
        raw_row_dict: dict[str, str] = {}
        for c_idx, val in enumerate(cells):
            col_label = (
                header_cells[c_idx].strip()
                if c_idx < len(header_cells) and header_cells[c_idx].strip()
                else f"column_{c_idx + 1}"
            )
            if val.strip():
                raw_row_dict[col_label] = val.strip()

        raw_name = _clean_text(_cell(cells, "name"))
        raw_sku = _clean_text(_cell(cells, "sku"))
        raw_qty = _cell(cells, "quantity")
        raw_unit = _clean_text(_cell(cells, "unit"))
        raw_category = _clean_text(_cell(cells, "category"))
        raw_threshold = _cell(cells, "reorder_threshold")
        raw_cost = _cell(cells, "unit_cost")
        raw_price = _cell(cells, "selling_price")
        raw_supplier = _clean_text(_cell(cells, "supplier_name"))
        raw_contact = _clean_text(_cell(cells, "supplier_contact"))

        issue_types: list[StockSheetIssueType] = []
        reasons: list[str] = []

        # Match existing inventory by SKU and name, flagging any SKU/name conflict.
        matched_by_sku: sqlite3.Row | None = by_sku.get(_normalize_key(raw_sku)) if raw_sku else None
        matched_by_name: sqlite3.Row | None = (
            by_name.get(_normalize_key(raw_name)) if raw_name else None
        )
        matched_row: sqlite3.Row | None = matched_by_sku or matched_by_name

        if (
            matched_by_sku is not None
            and raw_name
            and _normalize_key(raw_name) != _normalize_key(str(matched_by_sku["name"]))
        ):
            issue_types.append("sku_name_mismatch")
            reasons.append(
                f"Row {row_number}: SKU '{raw_sku}' belongs to '{matched_by_sku['name']}', "
                f"which conflicts with item name '{raw_name}'."
            )

        # Validate item name (required unless matched by SKU).
        if not raw_name and matched_row is None:
            issue_types.append("missing_name")
            reasons.append(f"Row {row_number}: item name is missing.")

        # Validate quantity.
        qty_val, extracted_unit, qty_err = _parse_quantity_and_unit(raw_qty)
        if qty_err == "missing":
            issue_types.append("missing_quantity")
            reasons.append(f"Row {row_number}: quantity is missing.")
        elif qty_err == "invalid":
            issue_types.append("invalid_quantity")
            reasons.append(
                f"Row {row_number}: quantity '{raw_qty.strip()}' could not be parsed as a number."
            )
        elif qty_err == "negative":
            issue_types.append("negative_quantity")
            reasons.append(
                f"Row {row_number}: quantity '{raw_qty.strip()}' cannot be negative."
            )

        # Validate optional prices.
        cost_val = _audit_optional_price(
            raw_cost,
            label="unit cost",
            row_number=row_number,
            issue_types=issue_types,
            reasons=reasons,
        )
        price_val = _audit_optional_price(
            raw_price,
            label="selling price",
            row_number=row_number,
            issue_types=issue_types,
            reasons=reasons,
        )

        # Validate optional reorder threshold.
        threshold_val, threshold_err = _parse_non_negative_number(raw_threshold)
        if threshold_err in {"invalid", "negative"}:
            issue_types.append("invalid_threshold")
            reasons.append(
                f"Row {row_number}: reorder threshold '{raw_threshold.strip()}' must be a non-negative number."
            )

        # Check for duplicate rows within this uploaded file.
        dup_first_row: int | None = None
        if matched_row is not None:
            inv_id = int(matched_row["id"])
            if inv_id in seen_existing_ids:
                dup_first_row = seen_existing_ids[inv_id]
        if dup_first_row is None and raw_sku:
            sku_key = _normalize_key(raw_sku)
            if sku_key in seen_skus:
                dup_first_row = seen_skus[sku_key]
        if dup_first_row is None and raw_name:
            name_key = _normalize_key(raw_name)
            if name_key in seen_names:
                dup_first_row = seen_names[name_key]

        if dup_first_row is not None:
            issue_types.append("duplicate_row")
            reasons.append(
                f"Row {row_number}: duplicate of row {dup_first_row} in the same stock sheet."
            )

        if issue_types:
            flagged_rows.append(
                StockSheetFlaggedRow(
                    row_number=row_number,
                    raw_name=raw_name or None,
                    raw_sku=raw_sku or None,
                    issue_types=issue_types,
                    reasons=reasons,
                    raw_row=raw_row_dict,
                )
            )
            continue

        assert qty_val is not None
        # Record valid row keys to catch subsequent duplicates within the same file.
        if matched_row is not None:
            seen_existing_ids[int(matched_row["id"])] = row_number
            seen_names[_normalize_key(str(matched_row["name"]))] = row_number
            seen_skus[_normalize_key(str(matched_row["sku"]))] = row_number
        if raw_name:
            seen_names[_normalize_key(raw_name)] = row_number
        if raw_sku:
            seen_skus[_normalize_key(raw_sku)] = row_number

        if matched_row is not None:
            qty_before = float(matched_row["quantity"])
            cost_before = float(matched_row["unit_cost"])
            price_before = float(matched_row["selling_price"])
            resolved_unit = raw_unit or extracted_unit or str(matched_row["unit"])
            resolved_category = raw_category or str(matched_row["category"])
            resolved_threshold = (
                threshold_val if threshold_val is not None else float(matched_row["reorder_threshold"])
            )
            resolved_cost = cost_val if cost_val is not None else cost_before
            resolved_price = price_val if price_val is not None else price_before
            resolved_supplier = raw_supplier or str(matched_row["supplier_name"])
            resolved_contact = raw_contact or str(matched_row["supplier_contact"])

            updates.append(
                StockSheetUpdatePreview(
                    row_number=row_number,
                    inventory_id=int(matched_row["id"]),
                    sku=str(matched_row["sku"]),
                    name=str(matched_row["name"]),
                    category=resolved_category,
                    unit=resolved_unit,
                    quantity_before=qty_before,
                    quantity_after=qty_val,
                    quantity_delta=round(qty_val - qty_before, 2),
                    reorder_threshold=resolved_threshold,
                    unit_cost_before=cost_before,
                    unit_cost_after=resolved_cost,
                    selling_price_before=price_before,
                    selling_price_after=resolved_price,
                    supplier_name=resolved_supplier,
                    supplier_contact=resolved_contact,
                )
            )
        else:
            resolved_category = raw_category or DEFAULT_CATEGORY
            resolved_unit = raw_unit or extracted_unit or DEFAULT_UNIT
            resolved_threshold = (
                threshold_val if threshold_val is not None else DEFAULT_REORDER_THRESHOLD
            )
            resolved_cost = cost_val if cost_val is not None else 0.0
            resolved_price = price_val if price_val is not None else 0.0
            resolved_supplier = raw_supplier or "Local Supplier"
            resolved_contact = raw_contact or ""

            if raw_sku and raw_sku.lower() not in existing_skus:
                resolved_sku = raw_sku.upper()
                existing_skus.add(resolved_sku.lower())
            else:
                resolved_sku = _generate_unique_sku(existing_skus, resolved_category)

            new_items.append(
                StockSheetNewItemPreview(
                    row_number=row_number,
                    sku=resolved_sku,
                    name=raw_name,
                    category=resolved_category,
                    quantity=qty_val,
                    unit=resolved_unit,
                    reorder_threshold=resolved_threshold,
                    unit_cost=resolved_cost,
                    selling_price=resolved_price,
                    supplier_name=resolved_supplier,
                    supplier_contact=resolved_contact,
                )
            )

    valid_rows = len(updates) + len(new_items)
    summary = StockSheetSummary(
        total_data_rows=total_data_rows,
        blank_rows_skipped=blank_rows_skipped,
        valid_rows=valid_rows,
        update_count=len(updates),
        new_item_count=len(new_items),
        flagged_count=len(flagged_rows),
    )

    if valid_rows == 0:
        tts_text = (
            f"Audited {safe_filename}, but found no valid rows to import. "
            f"{len(flagged_rows)} row{'s were' if len(flagged_rows) != 1 else ' was'} flagged with errors."
            if flagged_rows
            else f"Uploaded {safe_filename}, but it contained no inventory items to import."
        )
        return StockSheetUploadResponse(
            filename=safe_filename,
            file_type=file_type,
            detected_headers=detected_headers,
            summary=summary,
            updates=[],
            new_items=[],
            flagged_rows=flagged_rows,
            pending_action=None,
            hud_state="alert",
            tts_text=sanitize_tts(tts_text),
        )

    summary_parts = [f"Bulk stock import from {safe_filename}:"]
    action_bits: list[str] = []
    if updates:
        action_bits.append(
            f"update {len(updates)} existing inventory item{'s' if len(updates) != 1 else ''}"
        )
    if new_items:
        action_bits.append(
            f"add {len(new_items)} new inventory item{'s' if len(new_items) != 1 else ''}"
        )
    summary_parts.append(" and ".join(action_bits))
    if flagged_rows:
        summary_parts.append(
            f"({len(flagged_rows)} broken or duplicate row{'s' if len(flagged_rows) != 1 else ''} excluded)"
        )
    summary_text = " ".join(summary_parts) + "."

    payload: dict[str, Any] = {
        "filename": safe_filename,
        "updates": [item.model_dump() for item in updates],
        "new_items": [item.model_dump() for item in new_items],
        "flagged_count": len(flagged_rows),
    }
    diff_preview: dict[str, Any] = {
        "filename": safe_filename,
        "update_count": len(updates),
        "new_item_count": len(new_items),
        "flagged_count": len(flagged_rows),
        "updates": [
            {
                "action": "UPDATE",
                "inventory_id": item.inventory_id,
                "sku": item.sku,
                "name": item.name,
                "category": item.category,
                "unit": item.unit,
                "before": item.quantity_before,
                "after": item.quantity_after,
                "delta": item.quantity_delta,
                "reorder_threshold": item.reorder_threshold,
                "unit_cost_before": item.unit_cost_before,
                "unit_cost_after": item.unit_cost_after,
                "selling_price_before": item.selling_price_before,
                "selling_price_after": item.selling_price_after,
            }
            for item in updates
        ],
        "new_items": [
            {
                "action": "NEW_ITEM",
                "sku": item.sku,
                "name": item.name,
                "category": item.category,
                "quantity": item.quantity,
                "unit": item.unit,
                "unit_cost": item.unit_cost,
                "selling_price": item.selling_price,
            }
            for item in new_items
        ],
    }

    pending_action = stage_pending_action(
        db_path,
        action_type="bulk_update_stock",
        summary_text=summary_text,
        payload=payload,
        diff_preview=diff_preview,
    )

    tts_parts = [f"Cleaned stock sheet {safe_filename}."]
    if updates and new_items:
        tts_parts.append(
            f"Ready to update {len(updates)} existing item{'s' if len(updates) != 1 else ''} "
            f"and add {len(new_items)} new item{'s' if len(new_items) != 1 else ''}."
        )
    elif updates:
        tts_parts.append(
            f"Ready to update {len(updates)} existing inventory item{'s' if len(updates) != 1 else ''}."
        )
    else:
        tts_parts.append(
            f"Ready to add {len(new_items)} new inventory item{'s' if len(new_items) != 1 else ''}."
        )
    if flagged_rows:
        tts_parts.append(
            f"{len(flagged_rows)} broken or duplicate row{'s were' if len(flagged_rows) != 1 else ' was'} "
            "flagged and excluded."
        )
    tts_parts.append("Please confirm in one click to apply the stock update.")

    hud_state: HudState = "awaiting_confirmation"
    return StockSheetUploadResponse(
        filename=safe_filename,
        file_type=file_type,
        detected_headers=detected_headers,
        summary=summary,
        updates=updates,
        new_items=new_items,
        flagged_rows=flagged_rows,
        pending_action=pending_action,
        hud_state=hud_state,
        tts_text=sanitize_tts(" ".join(tts_parts)),
    )

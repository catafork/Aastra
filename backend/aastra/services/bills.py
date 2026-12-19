"""2-Stage Paper Bill Scanner, Deterministic Math Auditor, Duplicate Detector & Smart Split."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from aastra.config import Settings
from aastra.db import db_session
from aastra.formatting import format_npr, format_npr_spoken, format_qty, sanitize_tts
from aastra.schemas import (
    AuditedBillLineItem,
    BillAuditIssue,
    BillAuditReport,
    BillUploadResponse,
    DuplicateMatchType,
    ExtractedBillData,
    SmartSplitMatchedItem,
    SmartSplitPreview,
    SmartSplitUnmatchedItem,
)
from aastra.services.actions import stage_pending_action
from aastra.services.ai_client import AIClient

ALLOWED_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
)
MATH_TOLERANCE = 0.01


def _normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", value.strip())
    return cleaned if cleaned else None


def _normalize_key(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _validate_upload(file_bytes: bytes, filename: str, content_type: str) -> None:
    if not file_bytes:
        raise HTTPException(
            status_code=400,
            detail="Uploaded bill file is empty. Please upload a valid bill image.",
        )

    ext = Path(filename).suffix.lower()
    is_image_mime = content_type.lower().startswith("image/")
    if ext not in ALLOWED_IMAGE_EXTENSIONS and not is_image_mime:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported file type for paper bill upload. Please upload an image "
                "(PNG, JPG, JPEG, WEBP, GIF, or BMP)."
            ),
        )


def _detect_duplicate_bill(
    conn: sqlite3.Connection,
    *,
    vendor_name: str | None,
    bill_number: str | None,
    bill_date: str | None,
    computed_total: float,
    printed_total: float | None,
) -> tuple[sqlite3.Row | None, DuplicateMatchType | None]:
    """Check existing purchase/expense transactions for a duplicate or previously flagged bill."""
    if not vendor_name:
        return None, None

    if bill_number:
        row = conn.execute(
            """
            SELECT id, bill_number, bill_date, total_amount, audit_status
            FROM transactions
            WHERE type IN ('purchase', 'expense')
              AND LOWER(TRIM(vendor_or_customer)) = LOWER(TRIM(?))
              AND bill_number IS NOT NULL
              AND LOWER(TRIM(bill_number)) = LOWER(TRIM(?))
            ORDER BY id DESC
            LIMIT 1
            """,
            (vendor_name, bill_number),
        ).fetchone()
        if row is not None:
            return row, "vendor_and_bill_number"

    if not bill_number and bill_date:
        alt_total = printed_total if printed_total is not None else computed_total
        row = conn.execute(
            """
            SELECT id, bill_number, bill_date, total_amount, audit_status
            FROM transactions
            WHERE type IN ('purchase', 'expense')
              AND LOWER(TRIM(vendor_or_customer)) = LOWER(TRIM(?))
              AND bill_date IS NOT NULL
              AND TRIM(bill_date) = TRIM(?)
              AND (
                  ABS(total_amount - ?) <= ?
                  OR ABS(total_amount - ?) <= ?
              )
            ORDER BY id DESC
            LIMIT 1
            """,
            (vendor_name, bill_date, computed_total, MATH_TOLERANCE, alt_total, MATH_TOLERANCE),
        ).fetchone()
        if row is not None:
            return row, "vendor_date_and_total"

    return None, None


def _run_deterministic_audit(
    conn: sqlite3.Connection,
    extracted: ExtractedBillData,
) -> tuple[BillAuditReport, str | None, str | None, str | None]:
    """Stage 2 deterministic Python auditor for missing fields, line math, totals, and duplicates."""
    vendor_name = _normalize_text(extracted.vendor_name)
    bill_number = _normalize_text(extracted.bill_number)
    bill_date = _normalize_text(extracted.bill_date)

    missing_fields: list[str] = []
    issues: list[BillAuditIssue] = []

    if vendor_name is None:
        missing_fields.append("vendor_name")
        issues.append(
            BillAuditIssue(
                issue_type="missing_field",
                severity="warning",
                message="Missing required field: vendor_name was not found on the bill.",
            )
        )
    if bill_date is None:
        missing_fields.append("bill_date")
        issues.append(
            BillAuditIssue(
                issue_type="missing_field",
                severity="warning",
                message="Missing required field: bill_date was not found on the bill.",
            )
        )
    if bill_number is None:
        missing_fields.append("bill_number")
        issues.append(
            BillAuditIssue(
                issue_type="missing_field",
                severity="warning",
                message="Missing required field: bill_number was not found on the bill.",
            )
        )
    if not extracted.line_items:
        missing_fields.append("line_items")
        issues.append(
            BillAuditIssue(
                issue_type="missing_field",
                severity="critical",
                message="Missing required field: no line items were extracted from the bill.",
            )
        )

    audited_lines: list[AuditedBillLineItem] = []
    for idx, raw_line in enumerate(extracted.line_items, start=1):
        name = _normalize_text(raw_line.name) or f"Unnamed Item {idx}"
        qty = float(raw_line.quantity)
        unit_price = float(raw_line.unit_price)
        printed_line = (
            round(float(raw_line.printed_line_total), 2)
            if raw_line.printed_line_total is not None
            else None
        )

        if _normalize_text(raw_line.name) is None:
            issues.append(
                BillAuditIssue(
                    issue_type="missing_field",
                    severity="warning",
                    message=f"Line {idx}: item name is missing.",
                )
            )
        if qty <= 0:
            issues.append(
                BillAuditIssue(
                    issue_type="invalid_value",
                    severity="critical",
                    message=f"Line {idx} ({name}): quantity ({format_qty(qty)}) must be greater than zero.",
                )
            )
        if unit_price < 0:
            issues.append(
                BillAuditIssue(
                    issue_type="invalid_value",
                    severity="critical",
                    message=f"Line {idx} ({name}): unit price ({format_npr(unit_price)}) cannot be negative.",
                )
            )

        computed_line = round(max(qty, 0.0) * max(unit_price, 0.0), 2)
        math_diff = 0.0
        has_line_error = False
        if printed_line is not None and qty > 0 and unit_price >= 0:
            math_diff = round(printed_line - computed_line, 2)
            if abs(math_diff) > MATH_TOLERANCE:
                has_line_error = True
                issues.append(
                    BillAuditIssue(
                        issue_type="line_math_error",
                        severity="critical",
                        message=(
                            f"Line {idx} ({name}): {format_qty(qty)} x {format_npr(unit_price)} = "
                            f"{format_npr(computed_line)}, but bill printed {format_npr(printed_line)} "
                            f"(difference of {format_npr(abs(math_diff))})."
                        ),
                    )
                )

        audited_lines.append(
            AuditedBillLineItem(
                line_number=idx,
                name=name,
                quantity=qty,
                unit_price=unit_price,
                printed_line_total=printed_line,
                computed_total=computed_line,
                has_math_error=has_line_error,
                math_difference=math_diff,
            )
        )

    computed_subtotal = round(sum(line.computed_total for line in audited_lines), 2)
    printed_subtotal = (
        round(float(extracted.printed_subtotal), 2)
        if extracted.printed_subtotal is not None
        else None
    )
    tax = round(float(extracted.tax), 2)
    if tax < 0:
        issues.append(
            BillAuditIssue(
                issue_type="invalid_value",
                severity="critical",
                message=f"Tax amount ({format_npr(tax)}) cannot be negative.",
            )
        )
        tax = 0.0

    computed_total = round(computed_subtotal + tax, 2)
    printed_total = (
        round(float(extracted.printed_total), 2)
        if extracted.printed_total is not None
        else None
    )

    if printed_subtotal is not None:
        sub_diff = round(printed_subtotal - computed_subtotal, 2)
        if abs(sub_diff) > MATH_TOLERANCE:
            issues.append(
                BillAuditIssue(
                    issue_type="subtotal_mismatch",
                    severity="warning",
                    message=(
                        f"Subtotal mismatch: line items add up to {format_npr(computed_subtotal)}, "
                        f"but bill printed {format_npr(printed_subtotal)} "
                        f"(difference of {format_npr(abs(sub_diff))})."
                    ),
                )
            )

    total_difference = 0.0
    if printed_total is not None:
        total_difference = round(printed_total - computed_total, 2)
        if abs(total_difference) > MATH_TOLERANCE:
            issues.append(
                BillAuditIssue(
                    issue_type="total_mismatch",
                    severity="critical",
                    message=(
                        f"Grand total mismatch: computed {format_npr(computed_total)} "
                        f"(subtotal {format_npr(computed_subtotal)} + tax {format_npr(tax)}), "
                        f"but bill printed {format_npr(printed_total)} "
                        f"(difference of {format_npr(abs(total_difference))})."
                    ),
                )
            )

    matched_tx, match_type = _detect_duplicate_bill(
        conn,
        vendor_name=vendor_name,
        bill_number=bill_number,
        bill_date=bill_date,
        computed_total=computed_total,
        printed_total=printed_total,
    )

    is_duplicate = False
    duplicate_match_type: DuplicateMatchType | None = None
    duplicate_transaction_id: int | None = None
    resolves_flagged_transaction_id: int | None = None

    if matched_tx is not None and match_type is not None:
        matched_status = str(matched_tx["audit_status"])
        matched_id = int(matched_tx["id"])
        if matched_status == "flagged":
            resolves_flagged_transaction_id = matched_id
            issues.append(
                BillAuditIssue(
                    issue_type="resolves_flagged_bill",
                    severity="info",
                    message=(
                        f"Matches previously flagged bill #{matched_id} "
                        f"({matched_tx['bill_number'] or 'unnumbered'}). Confirming will "
                        f"update it with the corrected total of {format_npr(computed_total)} "
                        "and resolve its discrepancy alert."
                    ),
                )
            )
        else:
            is_duplicate = True
            duplicate_match_type = match_type
            duplicate_transaction_id = matched_id
            match_reason = (
                f"vendor '{vendor_name}' and bill number '{bill_number}'"
                if match_type == "vendor_and_bill_number"
                else f"vendor '{vendor_name}', date '{bill_date}', and total {format_npr(float(matched_tx['total_amount']))}"
            )
            issues.append(
                BillAuditIssue(
                    issue_type="duplicate_bill",
                    severity="critical",
                    message=(
                        f"Potential duplicate bill detected: matches already recorded transaction "
                        f"#{matched_id} by {match_reason}."
                    ),
                )
            )

    error_issue_types = {
        "missing_field",
        "invalid_value",
        "line_math_error",
        "subtotal_mismatch",
        "total_mismatch",
        "duplicate_bill",
    }
    has_errors = any(issue.issue_type in error_issue_types for issue in issues)

    report = BillAuditReport(
        has_errors=has_errors,
        missing_fields=missing_fields,
        audited_line_items=audited_lines,
        computed_subtotal=computed_subtotal,
        printed_subtotal=printed_subtotal,
        tax=tax,
        computed_total=computed_total,
        printed_total=printed_total,
        total_difference=total_difference,
        is_duplicate=is_duplicate,
        duplicate_match_type=duplicate_match_type,
        duplicate_transaction_id=duplicate_transaction_id,
        resolves_flagged_transaction_id=resolves_flagged_transaction_id,
        issues=issues,
    )
    return report, vendor_name, bill_number, bill_date


_GENERIC_ITEM_TOKENS: frozenset[str] = frozenset(
    {
        "pack",
        "packs",
        "packet",
        "packets",
        "box",
        "boxes",
        "carton",
        "cartons",
        "case",
        "cases",
        "piece",
        "pieces",
        "pcs",
        "unit",
        "units",
        "sack",
        "sacks",
        "bag",
        "bags",
        "bottle",
        "bottles",
        "gallon",
        "gallons",
        "liter",
        "liters",
        "litre",
        "litres",
        "gram",
        "grams",
        "kilogram",
        "kilograms",
        "ounce",
        "ounces",
        "pound",
        "pounds",
        "count",
        "can",
        "cans",
        "pkt",
        "pkts",
        "delivery",
        "deposit",
        "crate",
        "plastic",
        "charge",
        "charges",
        "fee",
        "tax",
        "vat",
        "misc",
        "other",
        "item",
    }
)

_SIZE_TOKEN_RE = re.compile(r"^\d+(?:ml|l|g|gm|kg|oz|lb|lbs|ct|pk|pcs)?$")


def _significant_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", text.lower())
        if len(tok) >= 3 and tok not in _GENERIC_ITEM_TOKENS and not _SIZE_TOKEN_RE.match(tok)
    }


def _match_bill_line_to_inventory(
    line_name: str,
    inv_rows: list[sqlite3.Row],
    by_name: dict[str, sqlite3.Row],
    by_sku: dict[str, sqlite3.Row],
) -> sqlite3.Row | None:
    key = _normalize_key(line_name)
    exact = by_name.get(key) or by_sku.get(key)
    if exact is not None:
        return exact

    line_tokens = _significant_tokens(line_name)
    if not line_tokens:
        return None

    best_row: sqlite3.Row | None = None
    best_overlap = 0
    tie = False
    for row in inv_rows:
        inv_tokens = _significant_tokens(str(row["name"]))
        overlap = len(line_tokens & inv_tokens)
        if overlap == 0:
            continue
        if overlap > best_overlap:
            best_overlap = overlap
            best_row = row
            tie = False
        elif overlap == best_overlap:
            tie = True

    if best_row is not None and not tie:
        inv_tokens = _significant_tokens(str(best_row["name"]))
        # Extra words may describe a different flavour or size.
        if line_tokens.issubset(inv_tokens):
            return best_row
    return None


def _apply_smart_split(
    conn: sqlite3.Connection,
    audited_lines: list[AuditedBillLineItem],
) -> SmartSplitPreview:
    """Match audited bill lines to existing Inventory Items without auto-creating junk SKUs."""
    inv_rows = conn.execute(
        "SELECT id, sku, name, quantity, unit FROM inventory ORDER BY id ASC"
    ).fetchall()

    by_name: dict[str, sqlite3.Row] = {_normalize_key(str(r["name"])): r for r in inv_rows}
    by_sku: dict[str, sqlite3.Row] = {_normalize_key(str(r["sku"])): r for r in inv_rows}
    running_qty: dict[int, float] = {int(r["id"]): float(r["quantity"]) for r in inv_rows}

    matched_items: list[SmartSplitMatchedItem] = []
    unmatched_items: list[SmartSplitUnmatchedItem] = []

    for line in audited_lines:
        inv_row = _match_bill_line_to_inventory(line.name, inv_rows, by_name, by_sku)
        if inv_row is not None and line.quantity > 0:
            inv_id = int(inv_row["id"])
            before = running_qty[inv_id]
            after = round(before + line.quantity, 2)
            running_qty[inv_id] = after
            matched_items.append(
                SmartSplitMatchedItem(
                    inventory_id=inv_id,
                    sku=str(inv_row["sku"]),
                    inventory_name=str(inv_row["name"]),
                    bill_item_name=line.name,
                    quantity_to_add=line.quantity,
                    unit=str(inv_row["unit"]),
                    quantity_before=before,
                    quantity_after=after,
                    unit_price=line.unit_price,
                    computed_total=line.computed_total,
                )
            )
        else:
            reason = (
                "Line has invalid quantity; excluded from stock updates."
                if inv_row is not None
                else "Not found in factory Inventory Items; recorded on the bill expense without creating a new SKU."
            )
            unmatched_items.append(
                SmartSplitUnmatchedItem(
                    name=line.name,
                    quantity=line.quantity,
                    unit_price=line.unit_price,
                    computed_total=line.computed_total,
                    reason=reason,
                )
            )

    return SmartSplitPreview(matched_items=matched_items, unmatched_items=unmatched_items)


def process_bill_upload(
    db_path: Path,
    settings: Settings,
    *,
    file_bytes: bytes,
    filename: str,
    content_type: str,
) -> BillUploadResponse:
    """Run the full 2-stage paper Bill upload pipeline and stage a 1-click Pending Action."""
    safe_filename = Path(filename or "bill.png").name
    _validate_upload(file_bytes, safe_filename, content_type)

    # Stage 1: Vision model extraction (mock or Cloud/Local OpenAI-compatible Vision).
    ai_client = AIClient(settings)
    extracted = ai_client.extract_bill(
        file_bytes=file_bytes,
        filename=safe_filename,
        content_type=content_type,
    )

    # Stage 2: Deterministic Python audit + duplicate check + Smart Split (read-only).
    with db_session(db_path) as conn:
        audit, vendor_name, bill_number, bill_date = _run_deterministic_audit(conn, extracted)
        smart_split = _apply_smart_split(conn, audit.audited_line_items)

    # Aggregate matched stock updates by inventory_id so duplicate lines accumulate cleanly.
    aggregated_updates: dict[int, dict[str, Any]] = {}
    for match in smart_split.matched_items:
        existing = aggregated_updates.get(match.inventory_id)
        if existing is None:
            aggregated_updates[match.inventory_id] = {
                "inventory_id": match.inventory_id,
                "sku": match.sku,
                "name": match.inventory_name,
                "unit": match.unit,
                "before": match.quantity_before,
                "after": match.quantity_after,
                "delta": match.quantity_to_add,
            }
        else:
            existing["delta"] = round(float(existing["delta"]) + match.quantity_to_add, 2)
            existing["after"] = match.quantity_after

    display_vendor = vendor_name or "Unknown Vendor"
    display_bill_num = bill_number or "Unnumbered"
    math_or_field_errors = [
        issue.message
        for issue in audit.issues
        if issue.issue_type != "resolves_flagged_bill"
    ]
    correction_types = {
        "line_math_error",
        "subtotal_mismatch",
        "total_mismatch",
        "invalid_value",
        "duplicate_bill",
    }
    had_discrepancies = (
        any(issue.issue_type in correction_types for issue in audit.issues)
        or audit.resolves_flagged_transaction_id is not None
    )

    audit_notes = (
        "; ".join(math_or_field_errors)
        if math_or_field_errors
        else "Paper bill math verified with zero discrepancies."
    )

    summary_parts = [
        (
            f"Record supplier bill {display_bill_num} from {display_vendor} for corrected total "
            f"{format_npr(audit.computed_total)}"
        )
    ]
    if audit.printed_total is not None and abs(audit.total_difference) > MATH_TOLERANCE:
        summary_parts.append(f"(corrected from printed {format_npr(audit.printed_total)})")
    if aggregated_updates:
        summary_parts.append(
            f"and increment stock for {len(aggregated_updates)} matched inventory "
            f"item{'s' if len(aggregated_updates) != 1 else ''}"
        )
    summary_text = " ".join(summary_parts) + "."

    payload: dict[str, Any] = {
        "vendor_name": display_vendor,
        "bill_number": bill_number,
        "bill_date": bill_date,
        "bill_type": extracted.bill_type,
        "items": [
            {
                "name": line.name,
                "quantity": line.quantity,
                "unit_price": line.unit_price,
                "total": line.computed_total,
            }
            for line in audit.audited_line_items
        ],
        "subtotal": audit.computed_subtotal,
        "tax": audit.tax,
        "total_amount": audit.computed_total,
        "printed_total": audit.printed_total,
        "bill_image_path": safe_filename,
        "had_discrepancies": had_discrepancies,
        "audit_notes": audit_notes,
        "matched_stock_updates": list(aggregated_updates.values()),
        "unmatched_items": [item.model_dump() for item in smart_split.unmatched_items],
        "resolves_flagged_transaction_id": audit.resolves_flagged_transaction_id,
        "is_duplicate": audit.is_duplicate,
    }

    diff_preview: dict[str, Any] = {
        "vendor_name": display_vendor,
        "bill_number": bill_number,
        "bill_date": bill_date,
        "bill_type": extracted.bill_type,
        "printed_total_npr": audit.printed_total,
        "corrected_total_npr": audit.computed_total,
        "discrepancy_count": len(math_or_field_errors),
        "is_duplicate": audit.is_duplicate,
        "resolves_flagged_transaction_id": audit.resolves_flagged_transaction_id,
        "stock_updates": list(aggregated_updates.values()),
        "unmatched_items": [
            {"name": item.name, "quantity": item.quantity, "computed_total": item.computed_total}
            for item in smart_split.unmatched_items
        ],
    }

    pending_action = stage_pending_action(
        db_path,
        action_type="record_bill",
        summary_text=summary_text,
        payload=payload,
        diff_preview=diff_preview,
    )

    # Natural spoken summary in NPR (markdown-free).
    tts_parts: list[str] = [f"Scanned bill from {display_vendor}."]
    if audit.is_duplicate:
        tts_parts.append("Alert: this looks like a duplicate of a bill already recorded as a transaction.")
    elif audit.resolves_flagged_transaction_id is not None:
        tts_parts.append("This matches your previously flagged bill and will resolve its discrepancy once confirmed.")

    if audit.printed_total is not None and abs(audit.total_difference) > MATH_TOLERANCE:
        tts_parts.append(
            f"I caught a math error of {format_npr_spoken(abs(audit.total_difference))}. "
            f"The printed total was {format_npr_spoken(audit.printed_total)}, "
            f"but the corrected total is {format_npr_spoken(audit.computed_total)}."
        )
    else:
        tts_parts.append(f"The verified total is {format_npr_spoken(audit.computed_total)}.")

    if aggregated_updates:
        tts_parts.append(
            f"{len(aggregated_updates)} inventory item{'s' if len(aggregated_updates) != 1 else ''} "
            "will be restocked"
            + (
                f", and {len(smart_split.unmatched_items)} unmatched physical "
                f"item{'s' if len(smart_split.unmatched_items) != 1 else ''} will stay out of inventory."
                if smart_split.unmatched_items
                else "."
            )
        )
    elif smart_split.unmatched_items:
        tts_parts.append(
            f"{len(smart_split.unmatched_items)} unmatched physical "
            f"item{'s' if len(smart_split.unmatched_items) != 1 else ''} will be recorded as expense only."
        )

    tts_parts.append("Please confirm to save the corrected bill.")

    return BillUploadResponse(
        filename=safe_filename,
        extracted=extracted,
        audit=audit,
        smart_split=smart_split,
        pending_action=pending_action,
        hud_state="awaiting_confirmation",
        tts_text=sanitize_tts(" ".join(tts_parts)),
    )

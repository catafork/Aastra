"""AASTRA Brain: live SQLite context, automatic Udharo reminders, and 1-action staging."""

from __future__ import annotations

import json
import math
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from aastra.config import Settings
from aastra.db import db_session
from aastra.formatting import (
    business_date,
    format_npr,
    format_npr_spoken,
    format_qty,
    line_total,
    sanitize_tts,
)
from aastra.schemas import (
    ChatResponse,
    CustomerReminderResponse,
    HudState,
    MessageChannel,
    PaymentStatus,
    PendingActionResponse,
)
from aastra.services.actions import execute_action_immediately, stage_pending_action
from aastra.services.ai_client import AIClient
from aastra.services.alerts import get_active_alerts
from aastra.services.commands import candidates, local_command
from aastra.services.customers import get_customer_detail, get_customers_space
from aastra.services.finance import compute_financial_kpis, get_loan_readiness_report
from aastra.services.inventory import get_inventory_space, insert_inventory_item_in_tx
from aastra.services.suggestions import format_pulse_for_prompt, get_business_pulse
from aastra.services.suppliers import research_nepal_suppliers

# Lightweight per-session state for multi-turn selling-price recovery (prevents Rs. 0 sales).
_PENDING_PRICE_CLARIFICATION: dict[tuple[str, str], dict[str, Any]] = {}


def _extract_price_reply(message: str) -> float | None:
    """Parse a standalone selling-price reply like '25', 'Rs. 25', or 'Rs 25 each'."""
    cleaned = message.strip().rstrip(".!?")
    match = re.fullmatch(
        r"(?:(?:it(?:'s| is)\s+|price\s+is\s+|set\s+(?:it\s+)?to\s+|at\s+)?)?"
        r"(?:(?:rs\.?|npr|रु|₹)\s*)?(\d[\d,]*(?:\.\d{1,2})?)"
        r"(?:\s*(?:rupees?|rs\.?|npr))?(?:\s*(?:each|per\s+\w+|/\w+))?",
        cleaned,
        re.IGNORECASE,
    )
    if not match:
        return None
    val = _safe_float(match.group(1))
    return round(val, 2) if val is not None and val > 0 else None


def _build_customer_scope_context(db_path: Path, customer_id: int | None) -> tuple[str, dict[str, Any] | None]:
    """Load live SQLite detail for a scoped Customer Space."""
    if customer_id is None:
        return "", None
    try:
        detail = get_customer_detail(db_path, customer_id)
    except Exception:
        return "", None
    cust = detail.customer
    bought_items: list[str] = []
    for entry in detail.purchase_history[:10]:
        for item in entry.items:
            bought_items.append(f"{format_qty(item.quantity)} {item.unit or 'units'} of {item.name} ({format_npr(item.total)})")
    items_summary = "; ".join(bought_items[:12]) if bought_items else "No itemized purchases yet"
    ctx = (
        f"SCOPED CUSTOMER SPACE: {cust.name} (id={cust.id}, role={cust.party_type}). "
        f"Total Bought: {format_npr(detail.total_bought)}, Total Paid: {format_npr(detail.total_paid)}, "
        f"Balance Due: {format_npr(detail.balance_due)}, Order Count: {detail.order_count}. "
        f"Purchases: {items_summary}."
    )
    return ctx, {
        "detail": detail,
        "items_summary": items_summary,
    }


def _answer_scoped_customer_question(
    message: str, scope_info: dict[str, Any]
) -> tuple[str, str, HudState] | None:
    """Deterministically answer buyer-specific questions from live SQLite records."""
    detail = scope_info["detail"]
    cust = detail.customer
    lowered = message.lower()
    is_write_intent = bool(
        re.search(
            r"\b(?:bought|sold|paid|settled|add|create|restock|update|send|draft|whatsapp|email)\b",
            lowered,
        )
        and re.search(r"\d", lowered)
    )
    if is_write_intent:
        return None
    if not re.search(
        r"\b(?:buy|bought|purchase|order|owe|balance|due|paid|pay|history|total|suggest|next|recommend|summary|spend|spent|item|what)\b|\?$",
        lowered,
    ):
        return None

    bought_items: list[str] = []
    for entry in detail.purchase_history[:8]:
        for item in entry.items:
            bought_items.append(f"{format_qty(item.quantity)} {item.unit or 'units'} {item.name}")
    items_text = ", ".join(bought_items[:6]) if bought_items else "no itemized purchases yet"

    if detail.balance_due > 0:
        suggestion = (
            f"Suggested next step: follow up on the {format_npr(detail.balance_due)} balance due "
            f"or record a partial payment when they visit."
        )
        hud: HudState = "alert"
    elif detail.order_count > 0:
        top_item = detail.purchase_history[0].items[0].name if detail.purchase_history and detail.purchase_history[0].items else "their usual items"
        suggestion = (
            f"Suggested next step: {cust.name} is fully paid up — consider offering a reorder "
            f"of {top_item} or starring them as a favourite."
        )
        hud = "idle"
    else:
        suggestion = (
            f"Suggested next step: log {cust.name}'s first sale directly from this Customer Space."
        )
        hud = "idle"

    reply = (
        f"{cust.name}: {detail.order_count} order{'s' if detail.order_count != 1 else ''}, "
        f"total bought {format_npr(detail.total_bought)}, total paid {format_npr(detail.total_paid)}, "
        f"balance due {format_npr(detail.balance_due)}. "
        f"Items bought: {items_text}. {suggestion}"
    )
    tts = (
        f"{cust.name} has {detail.order_count} orders totaling {format_npr_spoken(detail.total_bought)}, "
        f"with {format_npr_spoken(detail.total_paid)} paid and a balance due of "
        f"{format_npr_spoken(detail.balance_due)}. {suggestion}"
    )
    return reply, tts, hud


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_brain_context(db_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load compact live inventory and customer rows from SQLite."""
    with db_session(db_path) as conn:
        inv_rows = conn.execute(
            """
            SELECT id, sku, name, category, quantity, unit, reorder_threshold,
                   unit_cost, selling_price, supplier_name, supplier_contact
            FROM inventory
            ORDER BY name ASC
            """
        ).fetchall()
        cust_rows = conn.execute(
            """
            SELECT id, name, phone, address, udharo_balance, total_purchases, total_paid
            FROM customers
            ORDER BY udharo_balance DESC, name ASC
            """
        ).fetchall()

    return ([dict(row) for row in inv_rows], [dict(row) for row in cust_rows])


def _build_customer_reminder(
    db_path: Path, message: str, customers: list[dict[str, Any]]
) -> CustomerReminderResponse | None:
    """Detect any mentioned customer with unpaid Udharo and build a grounded reminder."""
    lowered = message.lower()
    matched: dict[str, Any] | None = None
    for cust in sorted(customers, key=lambda c: len(str(c["name"])), reverse=True):
        name = str(cust["name"]).lower()
        if name and name in lowered:
            matched = cust
            break
        first_word = name.split()[0] if name.split() else ""
        if len(first_word) >= 4 and re.search(rf"\b{re.escape(first_word)}\b", lowered):
            matched = cust
            break

    if matched is None:
        return None

    udharo = round(float(matched["udharo_balance"]), 2)
    if udharo <= 0:
        return None

    customer_id = int(matched["id"])
    customer_name = str(matched["name"])

    recent_items: list[str] = []
    with db_session(db_path) as conn:
        ledger_rows = conn.execute(
            """
            SELECT items_json
            FROM customer_ledger
            WHERE customer_id = ? AND entry_type IN ('sale_udharo', 'sale_partial')
            ORDER BY created_at DESC, id DESC
            LIMIT 3
            """,
            (customer_id,),
        ).fetchall()

    for row in ledger_rows:
        try:
            items = json.loads(str(row["items_json"]))
        except json.JSONDecodeError:
            continue
        if not isinstance(items, list):
            continue
        for entry in items:
            if not isinstance(entry, dict):
                continue
            item_name = str(entry.get("name", "")).strip()
            qty = float(entry.get("quantity", 0.0))
            if item_name:
                recent_items.append(f"{format_qty(qty)} x {item_name}")

    if recent_items:
        items_phrase = ", ".join(recent_items[:3])
        reminder_text = (
            f"Reminder: {customer_name} has an unpaid balance due of "
            f"{format_npr_spoken(udharo)} (including {items_phrase})."
        )
    else:
        reminder_text = (
            f"Reminder: {customer_name} has an unpaid balance due of "
            f"{format_npr_spoken(udharo)}."
        )

    return CustomerReminderResponse(
        customer_id=customer_id,
        customer_name=customer_name,
        udharo_balance=udharo,
        recent_unpaid_items=recent_items,
        reminder_text=sanitize_tts(reminder_text),
    )


def _build_system_prompt(
    inventory_items: list[dict[str, Any]],
    customers: list[dict[str, Any]],
    reminder: CustomerReminderResponse | None,
    pulse_summary: str,
) -> str:
    low_stock = [
        f"{item['name']} ({format_qty(float(item['quantity']))}/{format_qty(float(item['reorder_threshold']))} {item['unit']})"
        for item in inventory_items
        if float(item["quantity"]) <= float(item["reorder_threshold"])
    ]
    open_udharo = [
        f"{c['name']}: {format_npr(float(c['udharo_balance']))}"
        for c in customers
        if float(c["udharo_balance"]) > 0
    ]
    inv_catalog = [
        f"{item['name']} [{item['sku']}]: {format_qty(float(item['quantity']))} {item['unit']} @ {format_npr(float(item['selling_price']))}"
        for item in inventory_items[:40]
    ]
    customer_names = [str(c["name"]) for c in customers[:30]]
    lines = [
        "You are AASTRA, the AI operations assistant for a Nepal inventory factory operating in NPR (Rs.).",
        "Use read-only tools immediately to answer questions from live SQLite data.",
        (
            "For any state-changing action (sale, payment, updating existing stock, adding a brand-new "
            "inventory item, logging a supplier purchase or operating expense, or drafting a message), "
            "call exactly one mutating tool so it is staged for 1-click user confirmation."
        ),
        (
            "PAID-BY-DEFAULT RULE: Always set payment_status='paid' for sales unless the user explicitly "
            "writes credit wording such as 'on credit', 'unpaid', 'debt', 'pay later', or specifies a "
            "partial paid amount. Never mention the word 'Udharo' in default replies; use 'Paid (Cash)' "
            "or 'Credit / Balance Due'."
        ),
        (
            "GROUNDED UNITS RULE: Always preserve the exact unit from Current Inventory (for example, "
            "'Gallon' for Whole Milk or 'packet' for Biscuits). Never invent a different unit."
        ),
        "If an item mentioned by the user does not exist in Current Inventory and the user wants to add it, call add_inventory_item.",
        "If tool calling is unavailable, respond with a single JSON object: {\"tool\": \"...\", \"arguments\": {...}}.",
        pulse_summary,
        f"Current Inventory: {'; '.join(inv_catalog) if inv_catalog else 'Empty'}.",
        f"Known Customers: {', '.join(customer_names) if customer_names else 'None'}.",
        f"Low-stock items: {', '.join(low_stock) if low_stock else 'None'}.",
        f"Open Credit / Balance Due accounts: {', '.join(open_udharo) if open_udharo else 'None'}.",
    ]
    if reminder is not None:
        lines.append(f"Mentioned customer alert: {reminder.reminder_text}")
    return "\n".join(lines)


def _find_inventory_by_name(
    inventory_items: list[dict[str, Any]], item_name: str
) -> dict[str, Any] | None:
    matches = candidates(inventory_items, item_name)
    return matches[0] if len(matches) == 1 else None


def _safe_float(value: object) -> float | None:
    """Parse a numeric tool argument safely, returning None on invalid input."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", "").strip())
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _find_customer_by_name(
    customers: list[dict[str, Any]], customer_name: str, *, exact_only: bool = False
) -> dict[str, Any] | None:
    lowered = customer_name.strip().lower()
    if not lowered:
        return None
    for cust in customers:
        if str(cust["name"]).lower() == lowered:
            return cust
    # Single-word first-name shortcut (e.g. "Nitin" -> "Nitin Sharma") only when unambiguous;
    # multi-word names like "Ramesh Sharma" never merge into "Ramesh Traders".
    words = lowered.split()
    if len(words) == 1 and len(words[0]) >= 3:
        first_matches = [
            c for c in customers if str(c["name"]).lower().split()[:1] == words
        ]
        if len(first_matches) == 1:
            return first_matches[0]
    if exact_only:
        return None
    possible = [c for c in customers if lowered in str(c["name"]).lower()]
    return possible[0] if len(possible) == 1 else None


def _record_chat_history(
    db_path: Path,
    *,
    session_id: str,
    user_message: str,
    assistant_reply: str,
    metadata: dict[str, Any],
) -> None:
    now_iso = _utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO chat_history (session_id, role, content, metadata_json, created_at)
            VALUES (?, 'user', ?, '{}', ?)
            """,
            (session_id, user_message, now_iso),
        )
        conn.execute(
            """
            INSERT INTO chat_history (session_id, role, content, metadata_json, created_at)
            VALUES (?, 'assistant', ?, ?, ?)
            """,
            (session_id, assistant_reply, json.dumps(metadata), now_iso),
        )


def _auto_execute_action(
    db_path: Path,
    *,
    action_type: Any,
    summary_text: str,
    payload: dict[str, Any],
    diff_preview: dict[str, Any],
) -> tuple[bool, int | None, Any, str | None, HudState]:
    """Execute a clear, unambiguous write action in a single atomic SQLite transaction."""
    resolved = execute_action_immediately(
        db_path,
        action_type=action_type,
        summary_text=summary_text,
        payload=payload,
        diff_preview=diff_preview,
    )
    return (
        True,
        resolved.action.id,
        resolved.dashboard_state,
        resolved.tts_text,
        resolved.hud_state,
    )


def handle_chat_turn(
    db_path: Path,
    settings: Settings,
    *,
    message: str,
    session_id: str = "default",
    customer_id: int | None = None,
) -> ChatResponse:
    """Process one user message through live SQLite context, Smart Hybrid auto-execute, and Undo."""
    cleaned_message = message.strip()
    state_key = (str(db_path), session_id)
    inventory_items, customers = _load_brain_context(db_path)
    customer_scope_ctx, customer_scope_info = _build_customer_scope_context(db_path, customer_id)
    reminder = _build_customer_reminder(db_path, cleaned_message, customers)

    auto_executed = False
    undo_action_id: int | None = None
    dashboard_state = None
    pending_action: PendingActionResponse | None = None
    hud_state: HudState = "alert" if reminder is not None else "idle"
    reply = ""
    tts_text = ""

    # 1) Multi-turn price recovery: if awaiting selling price for an item, resolve it now.
    pending_price = _PENDING_PRICE_CLARIFICATION.get(state_key)
    if pending_price is not None:
        if cleaned_message.lower() in ("cancel", "nevermind", "never mind", "stop"):
            _PENDING_PRICE_CLARIFICATION.pop(state_key, None)
            reply = tts_text = "Cancelled. No Rs. 0 sale was recorded."
            _record_chat_history(
                db_path,
                session_id=session_id,
                user_message=cleaned_message,
                assistant_reply=reply,
                metadata={"hud_state": "idle"},
            )
            return ChatResponse(
                reply=reply,
                session_id=session_id,
                hud_state="idle",
                tts_text=sanitize_tts(tts_text),
            )
        replied_price = _extract_price_reply(cleaned_message)
        if replied_price is not None:
            _PENDING_PRICE_CLARIFICATION.pop(state_key, None)
            now_iso = _utc_now_iso()
            with db_session(db_path) as conn:
                if pending_price.get("is_new"):
                    raw_name = str(pending_price["item_name"]).strip()
                    qty_to_sell = float(pending_price["quantity"])
                    unit = str(pending_price.get("unit") or "units")
                    new_row = insert_inventory_item_in_tx(
                        conn,
                        name=raw_name,
                        raw_sku="",
                        category="General",
                        quantity=qty_to_sell,
                        unit=unit,
                        reorder_threshold=5.0,
                        unit_cost=0.0,
                        selling_price=replied_price,
                        supplier_name="Local Supplier",
                        supplier_contact="",
                        now_iso=now_iso,
                    )
                    target_item = dict(new_row)
                else:
                    inv_id = int(pending_price["inventory_id"])
                    conn.execute(
                        "UPDATE inventory SET selling_price = ?, updated_at = ? WHERE id = ?",
                        (replied_price, now_iso, inv_id),
                    )
                    row = conn.execute("SELECT * FROM inventory WHERE id = ?", (inv_id,)).fetchone()
                    target_item = dict(row) if row is not None else {}

            if target_item:
                qty = float(pending_price["quantity"])
                p_status = cast(PaymentStatus, str(pending_price.get("payment_status", "paid")))
                total_amt = line_total(qty, replied_price)
                paid_amt = total_amt if p_status == "paid" else (0.0 if p_status == "udharo" else float(pending_price.get("paid_amount", 0.0)))
                auto_executed, undo_action_id, dashboard_state, resolved_tts, hud_state = (
                    _auto_execute_action(
                        db_path,
                        action_type="log_sale",
                        summary_text=(
                            f"Log {p_status} sale: {format_qty(qty)} {target_item['unit']} of "
                            f"{target_item['name']} to {pending_price['customer_name']} for {format_npr(total_amt)}"
                        ),
                        payload={
                            "customer_name": pending_price["customer_name"],
                            "inventory_id": int(target_item["id"]),
                            "quantity": qty,
                            "unit_price": replied_price,
                            "unit": target_item["unit"],
                            "item_name": target_item["name"],
                            "payment_status": p_status,
                            "paid_amount": paid_amt,
                        },
                        diff_preview={
                            "customer_name": pending_price["customer_name"],
                            "item_name": target_item["name"],
                            "quantity": qty,
                            "unit": target_item["unit"],
                            "unit_price_npr": replied_price,
                            "total_amount_npr": total_amt,
                            "payment_status": p_status,
                        },
                    )
                )
                reply = (
                    f"Set selling price of {target_item['name']} to {format_npr(replied_price)}. "
                    f"{resolved_tts or ''}"
                ).strip()
                tts_text = reply
                _record_chat_history(
                    db_path,
                    session_id=session_id,
                    user_message=cleaned_message,
                    assistant_reply=reply,
                    metadata={"hud_state": hud_state, "undo_action_id": undo_action_id, "auto_executed": True},
                )
                return ChatResponse(
                    reply=reply,
                    session_id=session_id,
                    pending_action=None,
                    auto_executed=auto_executed,
                    undo_action_id=undo_action_id,
                    dashboard_state=dashboard_state,
                    hud_state=hud_state,
                    tts_text=sanitize_tts(tts_text),
                )
        else:
            # User moved on to a different command; clear stale price prompt.
            _PENDING_PRICE_CLARIFICATION.pop(state_key, None)

    # 2) Customer-scoped Q&A shortcut grounded in live SQLite records.
    if customer_scope_info is not None:
        scoped_answer = _answer_scoped_customer_question(cleaned_message, customer_scope_info)
        if scoped_answer is not None:
            reply, tts_text, hud_state = scoped_answer
            _record_chat_history(
                db_path,
                session_id=session_id,
                user_message=cleaned_message,
                assistant_reply=reply,
                metadata={"hud_state": hud_state, "customer_id": customer_id},
            )
            return ChatResponse(
                reply=reply,
                session_id=session_id,
                pending_action=None,
                hud_state=hud_state,
                tts_text=sanitize_tts(tts_text),
            )

    decision = local_command(cleaned_message, inventory_items, customers)
    live_pulse = None
    if decision is None:
        live_pulse = get_business_pulse(db_path)
        system_context = _build_system_prompt(
            inventory_items,
            customers,
            reminder,
            format_pulse_for_prompt(live_pulse),
        )
        if customer_scope_ctx:
            system_context = f"{customer_scope_ctx}\n{system_context}"

        client = AIClient(settings)
        decision = client.decide(
            cleaned_message,
            inventory_items=inventory_items,
            customers=customers,
            system_context=system_context,
        )

    tool_name = decision.tool_name
    args = decision.arguments

    if tool_name in ("get_inventory", "search_inventory"):
        item_query = str(args.get("item_query") or args.get("query") or "").strip()
        if item_query:
            matched_item = _find_inventory_by_name(inventory_items, item_query)
            if matched_item is not None:
                qty = float(matched_item["quantity"])
                threshold = float(matched_item["reorder_threshold"])
                price = float(matched_item["selling_price"])
                low_note = " This item is currently low on stock." if qty <= threshold else ""
                reply = (
                    f"You currently have {format_qty(qty)} {matched_item['unit']} of "
                    f"{matched_item['name']} in stock (selling price {format_npr(price)}).{low_note}"
                )
                tts_text = (
                    f"You have {format_qty(qty)} {matched_item['unit']} of {matched_item['name']} "
                    f"in stock at {format_npr_spoken(price)} each.{low_note}"
                )
                if qty <= threshold:
                    hud_state = "alert"
            else:
                options = candidates(inventory_items, item_query)
                reply = ("Which item? " + ", ".join(i["name"] for i in options[:5])
                         if options else f"I could not find an inventory item matching {item_query}.")
                tts_text = reply
        else:
            inv = get_inventory_space(db_path)
            reply = (
                f"You have {inv.summary.total_items} inventory items across "
                f"{inv.summary.total_categories} categories worth "
                f"{format_npr(inv.summary.total_inventory_value_npr)}. "
                f"{inv.summary.low_stock_count} items are low on stock."
            )
            tts_text = inv.tts_text
            if inv.summary.low_stock_count > 0:
                hud_state = "alert"

    elif tool_name == "get_low_stock_alerts":
        alerts_resp = get_active_alerts(db_path)
        alerts = alerts_resp.alerts
        if "low stock" in cleaned_message.lower():
            alerts = [alert for alert in alerts if alert.alert_type == "low_stock"]
        if not alerts:
            reply = "All clear! You have no active alerts right now."
            tts_text = reply
            hud_state = "idle"
        else:
            top_messages = "; ".join(a.message for a in alerts[:4])
            reply = f"You have {len(alerts)} active alerts: {top_messages}"
            tts_text = reply
            hud_state = "alert"

    elif tool_name == "get_customer_space":
        cust_query = str(args.get("customer_name", "")).strip()
        matched_cust = _find_customer_by_name(customers, cust_query) if cust_query else None
        if matched_cust is not None:
            bal = float(matched_cust["udharo_balance"])
            total_purchases = float(matched_cust["total_purchases"])
            if bal > 0:
                items_clause = ""
                if reminder is not None and reminder.recent_unpaid_items:
                    items_clause = f" for {', '.join(reminder.recent_unpaid_items[:3])}"
                reply = (
                    f"{matched_cust['name']} currently has a Credit / Balance Due of {format_npr(bal)}"
                    f"{items_clause} (total purchases {format_npr(total_purchases)})."
                )
                tts_text = (
                    f"{matched_cust['name']} has a balance due of {format_npr_spoken(bal)}"
                    f"{items_clause}, with total purchases of {format_npr_spoken(total_purchases)}."
                )
                hud_state = "alert"
            else:
                reply = (
                    f"{matched_cust['name']} has no outstanding balance due. "
                    f"Total purchases are {format_npr(total_purchases)}."
                )
                tts_text = (
                    f"{matched_cust['name']} has no outstanding balance due. "
                    f"Total purchases are {format_npr_spoken(total_purchases)}."
                )
            detail = get_customer_detail(db_path, int(matched_cust["id"]))
            recent = [f"{format_qty(i.quantity)} × {i.name}" for entry in detail.purchase_history[:3] for i in entry.items]
            reply += f" Paid {format_npr(float(matched_cust['total_paid']))}."
            if recent:
                reply += " Recent purchases include " + ", ".join(recent[:5]) + "."
            if detail.payment_history:
                reply += f" Latest payment {format_npr(detail.payment_history[0].paid_amount)}."
        elif cust_query:
            reply = tts_text = "I couldn't identify that customer. Please use the full name."
        else:
            cust_space = get_customers_space(db_path)
            reply = (
                f"You have {cust_space.summary.total_customers} parties. "
                f"{cust_space.summary.customers_with_udharo} have an unpaid balance due totaling "
                f"{format_npr(cust_space.summary.total_udharo_receivable_npr)}."
            )
            tts_text = cust_space.tts_text
            if cust_space.summary.total_udharo_receivable_npr > 0:
                hud_state = "alert"

    elif tool_name == "get_business_pulse":
        live_pulse = live_pulse or get_business_pulse(db_path)
        if not live_pulse.suggestions:
            reply = "Your factory Business Pulse is clear right now with no urgent items."
            tts_text = live_pulse.tts_text
            hud_state = "alert" if reminder is not None else "idle"
        else:
            top_items = "; ".join(
                f"{card.title} ({card.description})" for card in live_pulse.suggestions[:4]
            )
            reply = (
                f"Here is your live Business Pulse ({live_pulse.summary.high_priority_count} "
                f"high-priority actions): {top_items}"
            )
            tts_text = live_pulse.tts_text
            hud_state = (
                "alert" if (reminder is not None or live_pulse.hud_state == "alert") else "idle"
            )

    elif tool_name == "research_supplier_prices":
        item_query = str(args.get("item") or args.get("item_name") or "").strip()
        if not item_query:
            reply = "Please specify which inventory item you would like to compare Nepal supplier prices for."
            tts_text = reply
            hud_state = "alert"
        else:
            research = research_nepal_suppliers(db_path, item_query)
            options_summary = "; ".join(
                f"{q.supplier_name} ({q.city}): {format_npr(q.unit_price_npr)}/{research.unit} "
                f"(est. {format_npr(q.estimated_total_npr)})"
                for q in research.suppliers[:3]
            )
            reply = f"{research.recommended_action} Options compared: {options_summary}."
            tts_text = research.tts_text
            hud_state = "idle" if reminder is None else "alert"

    elif tool_name == "get_loan_readiness":
        report = get_loan_readiness_report(db_path)
        top_tip = (
            f" Next step: {report.improvement_actions[0].description}"
            if report.improvement_actions
            else ""
        )
        reply = (
            f"Your factory is in {report.tier} tier with a Record Hygiene Score of "
            f"{report.record_hygiene_score}/100 and an eligible credit estimate of "
            f"{format_npr(report.eligible_credit_npr)} (ledger surplus {format_npr(report.net_profit)}, "
            f"inventory asset value {format_npr(report.inventory_asset_value)}).{top_tip}"
        )
        tts_text = report.tts_text
        hud_state = "alert" if reminder is not None else report.hud_state

    elif tool_name == "get_financial_summary":
        with db_session(db_path) as conn:
            tx_rows = conn.execute(
                "SELECT type, total_amount, paid_amount, cost_of_goods_sold, items_json, audit_notes FROM transactions"
            ).fetchall()
        kpis = compute_financial_kpis(tx_rows)
        reply = (
            f"Net Sales are {format_npr(kpis['net_sales_npr'])}, "
            f"Net Cash Flow is {format_npr(kpis['net_cash_flow_npr'])}, and "
            f"Estimated Profit (after {format_npr(kpis['cost_of_goods_sold_npr'])} COGS and "
            f"{format_npr(kpis['operating_expenses_npr'])} operating expenses) is "
            f"{format_npr(kpis['estimated_profit_npr'])}."
        )
        tts_text = (
            f"Net sales are {format_npr_spoken(kpis['net_sales_npr'])}. "
            f"Net cash flow is {format_npr_spoken(kpis['net_cash_flow_npr'])}. "
            f"Estimated profit is {format_npr_spoken(kpis['estimated_profit_npr'])}."
        )

    elif tool_name == "log_sale":
        customer_name = str(args.get("customer_name", "Walk-in Customer")).strip() or "Walk-in Customer"
        item_name = str(args.get("item_name", "")).strip()
        quantity = _safe_float(args.get("quantity"))
        inline_unit_price = _safe_float(args.get("inline_unit_price"))
        payment_status = cast(PaymentStatus, str(args.get("payment_status", "paid")))
        if payment_status not in ("paid", "udharo", "partial"):
            payment_status = "paid"

        matched_item = _find_inventory_by_name(inventory_items, item_name)
        if quantity is None or not 0 < quantity <= 1_000_000_000 or quantity != round(quantity, 2):
            reply = "I could not understand the quantity for that sale. Please specify a valid quantity."
            tts_text = reply
            hud_state = "alert"
        elif matched_item is None:
            if inline_unit_price is not None and inline_unit_price > 0:
                now_iso = _utc_now_iso()
                unit = str(args.get("unit") or "units").strip() or "units"
                with db_session(db_path) as conn:
                    created_row = insert_inventory_item_in_tx(
                        conn,
                        name=item_name,
                        raw_sku="",
                        category="General",
                        quantity=quantity,
                        unit=unit,
                        reorder_threshold=5.0,
                        unit_cost=0.0,
                        selling_price=round(inline_unit_price, 2),
                        supplier_name="Local Supplier",
                        supplier_contact="",
                        now_iso=now_iso,
                    )
                    matched_item = dict(created_row)
            else:
                _PENDING_PRICE_CLARIFICATION[state_key] = {
                    "is_new": True,
                    "item_name": item_name,
                    "unit": str(args.get("unit") or "units").strip() or "units",
                    "customer_name": customer_name,
                    "quantity": quantity,
                    "payment_status": payment_status,
                    "paid_amount": _safe_float(args.get("paid_amount")) or 0.0,
                }
                reply = (
                    f"I don't have '{item_name}' in Stock yet (so I won't save a Rs. 0 sale). "
                    f"What is the selling price per unit in Rs.? Reply like 'Rs. 25' or '25 each'."
                )
                tts_text = f"I don't have {item_name} in stock yet. What is the selling price per unit in rupees?"
                hud_state = "awaiting_confirmation"
        if matched_item is not None and not reply:
            unit_price = float(matched_item["selling_price"])
            if unit_price <= 0:
                if inline_unit_price is not None and inline_unit_price > 0:
                    unit_price = round(inline_unit_price, 2)
                    with db_session(db_path) as conn:
                        conn.execute(
                            "UPDATE inventory SET selling_price = ?, updated_at = ? WHERE id = ?",
                            (unit_price, _utc_now_iso(), int(matched_item["id"])),
                        )
                    matched_item["selling_price"] = unit_price
                else:
                    _PENDING_PRICE_CLARIFICATION[state_key] = {
                        "is_new": False,
                        "inventory_id": int(matched_item["id"]),
                        "item_name": matched_item["name"],
                        "unit": matched_item["unit"],
                        "customer_name": customer_name,
                        "quantity": quantity,
                        "payment_status": payment_status,
                        "paid_amount": _safe_float(args.get("paid_amount")) or 0.0,
                    }
                    reply = (
                        f"'{matched_item['name']}' doesn't have a selling price yet (so I won't save a Rs. 0 sale). "
                        f"What is the selling price per {matched_item['unit']} in Rs.? Reply like 'Rs. 25' or '25 each'."
                    )
                    tts_text = f"{matched_item['name']} has no selling price yet. What price per {matched_item['unit']} should I set?"
                    hud_state = "awaiting_confirmation"
            elif payment_status == "partial" and not 0 < (_safe_float(args.get("paid_amount")) or 0) < line_total(quantity, unit_price):
                reply = tts_text = "Enter a partial payment between zero and the sale total."
                hud_state = "alert"
            elif quantity > float(matched_item["quantity"]):
                available_qty = float(matched_item["quantity"])
                reply = (
                    f"Cannot record sale of {format_qty(quantity)} {matched_item['unit']} of "
                    f"{matched_item['name']}: only {format_qty(available_qty)} {matched_item['unit']} "
                    "currently available in stock. Inventory was not changed."
                )
                tts_text = reply
                hud_state = "alert"

            if not reply:
                current_qty = float(matched_item["quantity"])
                total_amount = line_total(quantity, unit_price)
                if payment_status == "paid":
                    paid_amount = total_amount
                    udharo_amount = 0.0
                elif payment_status == "udharo":
                    paid_amount = 0.0
                    udharo_amount = total_amount
                else:
                    parsed_paid = _safe_float(args.get("paid_amount"))
                    paid_amount = round(parsed_paid if parsed_paid is not None else 0.0, 2)
                    paid_amount = max(0.0, min(total_amount, paid_amount))
                    udharo_amount = round(total_amount - paid_amount, 2)

                existing_cust = _find_customer_by_name(customers, customer_name, exact_only=True)
                resolved_cust_name = str(existing_cust["name"]) if existing_cust else customer_name
                current_udharo = float(existing_cust["udharo_balance"]) if existing_cust else 0.0

                payment_label = (
                    "Credit / Balance Due"
                    if payment_status == "udharo"
                    else ("Partial Payment" if payment_status == "partial" else "Paid (Cash)")
                )
                summary_text = (
                    f"Log {payment_label} sale: {format_qty(quantity)} {matched_item['unit']} of "
                    f"{matched_item['name']} to {resolved_cust_name} for {format_npr(total_amount)}"
                )
                diff_preview = {
                    "customer_name": resolved_cust_name,
                    "item_name": matched_item["name"],
                    "quantity_before": current_qty,
                    "quantity_after": round(current_qty - quantity, 2),
                    "unit": matched_item["unit"],
                    "unit_price_npr": unit_price,
                    "total_amount_npr": total_amount,
                    "payment_status": payment_status,
                    "paid_amount_npr": paid_amount,
                    "udharo_amount_npr": udharo_amount,
                    "customer_udharo_before_npr": current_udharo,
                    "customer_udharo_after_npr": round(current_udharo + udharo_amount, 2),
                }
                payload = {
                    "customer_name": resolved_cust_name,
                    "inventory_id": int(matched_item["id"]),
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "unit": matched_item["unit"],
                    "item_name": matched_item["name"],
                    "payment_status": payment_status,
                    "paid_amount": paid_amount,
                }
                auto_executed, undo_action_id, dashboard_state, resolved_tts, hud_state = (
                    _auto_execute_action(
                        db_path,
                        action_type="log_sale",
                        summary_text=summary_text,
                        payload=payload,
                        diff_preview=diff_preview,
                    )
                )
                reply = (
                    f"Recorded {payment_label} sale: {format_qty(quantity)} {matched_item['unit']} of "
                    f"{matched_item['name']} to {resolved_cust_name} for {format_npr(total_amount)}. "
                    f"Stock is now {format_qty(round(current_qty - quantity, 2))} {matched_item['unit']}."
                )
                if payment_status == "udharo":
                    reply += f" Balance due: {format_npr(round(current_udharo + udharo_amount, 2))}."
                elif payment_status == "partial":
                    reply += f" ({format_npr(paid_amount)} paid, {format_npr(udharo_amount)} due.)"
                tts_text = resolved_tts or reply

    elif tool_name == "record_payment":
        customer_name = str(args.get("customer_name", "")).strip()
        parsed_amount = _safe_float(args.get("amount"))
        amount = round(parsed_amount, 2) if parsed_amount is not None else 0.0
        matched_cust = _find_customer_by_name(customers, customer_name, exact_only=True)
        if matched_cust is None or amount <= 0:
            reply = "Please specify an existing customer and a valid payment amount in rupees."
            tts_text = reply
            hud_state = "alert"
        else:
            current_balance = round(float(matched_cust["udharo_balance"]), 2)
            new_balance = round(max(0.0, current_balance - amount), 2)
            summary_text = (
                f"Record balance payment of {format_npr(amount)} from {matched_cust['name']}"
            )
            diff_preview = {
                "customer_name": matched_cust["name"],
                "payment_amount_npr": amount,
                "udharo_before_npr": current_balance,
                "udharo_after_npr": new_balance,
            }
            payload = {
                "customer_id": int(matched_cust["id"]),
                "amount": amount,
            }
            auto_executed, undo_action_id, dashboard_state, resolved_tts, hud_state = (
                _auto_execute_action(
                    db_path,
                    action_type="record_payment",
                    summary_text=summary_text,
                    payload=payload,
                    diff_preview=diff_preview,
                )
            )
            reply = (
                f"Recorded payment of {format_npr(amount)} from {matched_cust['name']}. "
                f"Balance due dropped from {format_npr(current_balance)} to {format_npr(new_balance)}."
            )
            tts_text = resolved_tts or reply

    elif tool_name == "update_stock":
        item_name = str(args.get("item_name", "")).strip()
        matched_item = _find_inventory_by_name(inventory_items, item_name)
        parsed_delta = _safe_float(args.get("delta")) if "delta" in args and args.get("delta") is not None else None
        parsed_new_qty = (
            _safe_float(args.get("new_quantity"))
            if "new_quantity" in args and args.get("new_quantity") is not None
            else None
        )
        if matched_item is None or (parsed_delta is None and parsed_new_qty is None):
            reply = "Please specify a valid inventory item and numeric quantity to update stock."
            tts_text = reply
            hud_state = "alert"
        else:
            current_qty = float(matched_item["quantity"])
            if parsed_delta is not None:
                target_qty = round(current_qty + parsed_delta, 2)
                payload = {"inventory_id": int(matched_item["id"]), "delta": parsed_delta}
            else:
                assert parsed_new_qty is not None
                target_qty = round(parsed_new_qty, 2)
                payload = {"inventory_id": int(matched_item["id"]), "new_quantity": target_qty}

            summary_text = (
                f"Update {matched_item['name']} stock from {format_qty(current_qty)} to "
                f"{format_qty(target_qty)} {matched_item['unit']}"
            )
            diff_preview = {
                "item_name": matched_item["name"],
                "quantity_before": current_qty,
                "quantity_after": target_qty,
                "unit": matched_item["unit"],
            }
            auto_executed, undo_action_id, dashboard_state, resolved_tts, hud_state = (
                _auto_execute_action(
                    db_path,
                    action_type="update_stock",
                    summary_text=summary_text,
                    payload=payload,
                    diff_preview=diff_preview,
                )
            )
            reply = (
                f"Updated {matched_item['name']} stock from {format_qty(current_qty)} "
                f"to {format_qty(target_qty)} {matched_item['unit']}."
            )
            tts_text = resolved_tts or reply

    elif tool_name == "add_inventory_item":
        raw_name = str(args.get("name") or args.get("item_name") or "").strip()
        parsed_qty = _safe_float(args.get("quantity"))
        unit = str(args.get("unit") or "units").strip() or "units"
        parsed_price = _safe_float(args.get("selling_price"))
        selling_price = round(parsed_price, 2) if parsed_price is not None and parsed_price >= 0 else 0.0
        parsed_cost = _safe_float(args.get("unit_cost"))
        unit_cost = (
            round(parsed_cost, 2)
            if parsed_cost is not None and parsed_cost >= 0
            else 0.0
        )
        category = str(args.get("category") or "General").strip() or "General"
        parsed_reorder = _safe_float(args.get("reorder_threshold"))
        reorder_threshold = (
            round(parsed_reorder, 2)
            if parsed_reorder is not None and parsed_reorder >= 0
            else 5.0
        )
        supplier_name = str(args.get("supplier_name") or "Local Supplier").strip() or "Local Supplier"

        if len(raw_name) < 2 or parsed_qty is None or parsed_qty < 0:
            reply = "Please specify a valid product name and non-negative quantity to add to inventory."
            tts_text = reply
            hud_state = "alert"
        else:
            existing_exact = next(
                (i for i in inventory_items if str(i["name"]).strip().lower() == raw_name.lower()),
                None,
            )
            if existing_exact is not None:
                current_qty = float(existing_exact["quantity"])
                target_qty = round(current_qty + parsed_qty, 2)
                summary_text = (
                    f"Add {format_qty(parsed_qty)} {existing_exact['unit']} to {existing_exact['name']} "
                    f"({format_qty(current_qty)} -> {format_qty(target_qty)})"
                )
                diff_preview = {
                    "item_name": existing_exact["name"],
                    "quantity_before": current_qty,
                    "quantity_after": target_qty,
                    "unit": existing_exact["unit"],
                }
                pending_action = stage_pending_action(
                    db_path,
                    action_type="update_stock",
                    summary_text=summary_text,
                    payload={"inventory_id": int(existing_exact["id"]), "delta": parsed_qty},
                    diff_preview=diff_preview,
                )
                hud_state = "awaiting_confirmation"
                reply = (
                    f"{existing_exact['name']} is already in stock. Ready to add "
                    f"{format_qty(parsed_qty)} {existing_exact['unit']} "
                    f"(from {format_qty(current_qty)} to {format_qty(target_qty)}). Please confirm."
                )
                tts_text = (
                    f"Ready to add {format_qty(parsed_qty)} {existing_exact['unit']} of "
                    f"{existing_exact['name']}. Tap confirm to save."
                )
            else:
                existing_skus = {str(i["sku"]).upper() for i in inventory_items}
                prefix = re.sub(r"[^A-Z0-9]", "", raw_name.upper())[:4] or "ITEM"
                sku = f"NEW-{prefix}-{secrets.token_hex(2).upper()}"
                while sku.upper() in existing_skus:
                    sku = f"NEW-{prefix}-{secrets.token_hex(2).upper()}"

                new_item_entry = {
                    "sku": sku,
                    "name": raw_name,
                    "category": category,
                    "quantity": round(parsed_qty, 2),
                    "unit": unit,
                    "reorder_threshold": reorder_threshold,
                    "unit_cost": unit_cost,
                    "selling_price": selling_price,
                    "supplier_name": supplier_name,
                    "supplier_contact": "",
                }
                summary_text = (
                    f"Add new inventory item: {raw_name} ({format_qty(parsed_qty)} {unit}"
                    + (f", selling price {format_npr(selling_price)}" if selling_price > 0 else "")
                    + ")"
                )
                diff_preview = {
                    "item_name": raw_name,
                    "sku": sku,
                    "quantity_after": round(parsed_qty, 2),
                    "unit": unit,
                    "selling_price_npr": selling_price,
                    "category": category,
                }
                pending_action = stage_pending_action(
                    db_path,
                    action_type="update_stock",
                    summary_text=summary_text,
                    payload={"create_new": True, **new_item_entry},
                    diff_preview=diff_preview,
                )
                hud_state = "awaiting_confirmation"
                reply = (
                    f"Ready to add new item {raw_name} with {format_qty(parsed_qty)} {unit} "
                    f"to your inventory. Please confirm to save."
                )
                tts_text = (
                    f"I prepared a new inventory item: {format_qty(parsed_qty)} {unit} of "
                    f"{raw_name}. Tap confirm to add it to your stock."
                )

    elif tool_name == "log_purchase":
        vendor_name = str(args.get("vendor_name") or "Local Supplier").strip() or "Local Supplier"
        item_name = str(args.get("item_name") or "Supplier Stock Purchase").strip()
        parsed_qty = _safe_float(args.get("quantity"))
        qty = round(parsed_qty, 2) if parsed_qty is not None and parsed_qty > 0 else 1.0
        parsed_total = _safe_float(args.get("total_amount"))
        parsed_unit_price = _safe_float(args.get("unit_price"))
        matched_item = _find_inventory_by_name(inventory_items, item_name)

        if parsed_total is not None and parsed_total > 0:
            total_amount = round(parsed_total, 2)
            unit_price = round(total_amount / qty, 2) if qty > 0 else total_amount
        elif parsed_unit_price is not None and parsed_unit_price > 0:
            unit_price = round(parsed_unit_price, 2)
            total_amount = round(unit_price * qty, 2)
        elif matched_item is not None:
            unit_price = float(matched_item["unit_cost"])
            total_amount = round(unit_price * qty, 2)
        else:
            total_amount = 0.0
            unit_price = 0.0

        if total_amount <= 0:
            reply = "Please specify a positive purchase amount in rupees."
            tts_text = reply
            hud_state = "alert"
        else:
            matched_updates: list[dict[str, Any]] = []
            if matched_item is not None and qty > 0:
                before_qty = float(matched_item["quantity"])
                matched_updates.append(
                    {
                        "inventory_id": int(matched_item["id"]),
                        "sku": matched_item["sku"],
                        "name": matched_item["name"],
                        "unit": matched_item["unit"],
                        "before": before_qty,
                        "after": round(before_qty + qty, 2),
                        "delta": qty,
                    }
                )
            display_item = str(matched_item["name"]) if matched_item else item_name
            summary_text = (
                f"Record purchase from {vendor_name}: {format_qty(qty)} x {display_item} "
                f"for {format_npr(total_amount)}"
            )
            payload = {
                "transaction_type": "purchase",
                "vendor_name": vendor_name,
                "bill_number": None,
                "bill_date": business_date(),
                "items": [
                    {
                        **({"inventory_id": matched_item["id"], "stock_delta": qty} if matched_item else {}),
                        "name": display_item,
                        "quantity": qty,
                        "unit_price": unit_price,
                        "total": total_amount,
                    }
                ],
                "subtotal": total_amount,
                "tax": 0.0,
                "total_amount": total_amount,
                "had_discrepancies": False,
                "audit_notes": f"Purchase from {vendor_name} confirmed via AASTRA.",
                "matched_stock_updates": matched_updates,
            }
            diff_preview = {
                "vendor_name": vendor_name,
                "item_name": display_item,
                "quantity": qty,
                "corrected_total_npr": total_amount,
                "stock_updates": matched_updates,
            }
            pending_action = stage_pending_action(
                db_path,
                action_type="record_bill",
                summary_text=summary_text,
                payload=payload,
                diff_preview=diff_preview,
            )
            hud_state = "awaiting_confirmation"
            stock_note = (
                f" and restock {display_item} by {format_qty(qty)}" if matched_updates else ""
            )
            reply = (
                f"Ready to record a {format_npr(total_amount)} purchase from {vendor_name}"
                f"{stock_note}. Please confirm to save."
            )
            tts_text = (
                f"I prepared a purchase of {format_npr_spoken(total_amount)} from {vendor_name}"
                f"{stock_note}. Tap confirm to save."
            )

    elif tool_name == "log_expense":
        description = str(args.get("description") or "Operating Expense").strip()
        vendor_name = str(args.get("vendor_name") or description).strip()
        parsed_amount = _safe_float(args.get("amount"))
        amount = round(parsed_amount, 2) if parsed_amount is not None else 0.0

        if amount <= 0:
            reply = "Please specify a valid positive expense amount in rupees."
            tts_text = reply
            hud_state = "alert"
        else:
            summary_text = f"Record expense: {description} for {format_npr(amount)}"
            payload = {
                "transaction_type": "expense",
                "vendor_name": vendor_name,
                "bill_number": None,
                "bill_date": business_date(),
                "items": [
                    {
                        "name": description,
                        "quantity": 1.0,
                        "unit_price": amount,
                        "total": amount,
                    }
                ],
                "subtotal": amount,
                "tax": 0.0,
                "total_amount": amount,
                "had_discrepancies": False,
                "audit_notes": f"Expense recorded via AASTRA: {description}",
                "matched_stock_updates": [],
            }
            diff_preview = {
                "description": description,
                "vendor_name": vendor_name,
                "total_amount_npr": amount,
                "type": "expense",
            }
            pending_action = stage_pending_action(
                db_path,
                action_type="record_bill",
                summary_text=summary_text,
                payload=payload,
                diff_preview=diff_preview,
            )
            hud_state = "awaiting_confirmation"
            reply = (
                f"Ready to record an expense of {format_npr(amount)} for {description}. "
                "Please confirm to save."
            )
            tts_text = (
                f"I prepared an expense of {format_npr_spoken(amount)} for {description}. "
                "Tap confirm to save."
            )

    elif tool_name == "draft_message":
        channel = cast(MessageChannel, str(args.get("channel", "local")))
        if channel not in ("whatsapp", "email", "local"):
            channel = "local"
        recipient_name = str(args.get("recipient_name", "Factory Contact")).strip()
        recipient_contact = str(args.get("recipient_contact", "")).strip()
        subject = str(args.get("subject", f"Message for {recipient_name}")).strip()
        body = str(args.get("body", "")).strip()

        summary_text = f"Send {channel} message to {recipient_name}: {subject}"
        diff_preview = {
            "channel": channel,
            "recipient_name": recipient_name,
            "recipient_contact": recipient_contact,
            "subject": subject,
            "body": body,
        }
        payload = dict(diff_preview)
        pending_action = stage_pending_action(
            db_path,
            action_type="send_message",
            summary_text=summary_text,
            payload=payload,
            diff_preview=diff_preview,
        )
        hud_state = "awaiting_confirmation"
        reply = (
            f"I drafted a {channel} message to {recipient_name} ({subject}). "
            "Please confirm to send and log it in the Outbox."
        )
        tts_text = (
            f"I drafted a {channel} message to {recipient_name}. Tap confirm to send it."
        )

    else:
        reply = decision.direct_reply or "How can I help with your factory operations today?"
        tts_text = reply

    # Always weave automatic unpaid Udharo reminder into reply & tts_text if not already stated.
    if reminder is not None:
        bal_str = format_npr(reminder.udharo_balance)
        bal_spoken = format_npr_spoken(reminder.udharo_balance)
        already_mentioned = (
            bal_str.lower() in reply.lower() or bal_spoken.lower() in reply.lower()
        )
        if not already_mentioned:
            reply = f"{reply} {reminder.reminder_text}"
            tts_text = f"{tts_text} {reminder.reminder_text}"

    clean_tts = sanitize_tts(tts_text)
    _record_chat_history(
        db_path,
        session_id=session_id,
        user_message=cleaned_message,
        assistant_reply=reply,
        metadata={
            "hud_state": hud_state,
            "pending_action_id": pending_action.id if pending_action else None,
            "undo_action_id": undo_action_id,
            "auto_executed": auto_executed,
            "customer_reminder": reminder.model_dump() if reminder else None,
        },
    )

    return ChatResponse(
        reply=reply,
        session_id=session_id,
        pending_action=pending_action,
        auto_executed=auto_executed,
        undo_action_id=undo_action_id,
        dashboard_state=dashboard_state,
        customer_reminder=reminder,
        hud_state=hud_state,
        tts_text=clean_tts,
    )

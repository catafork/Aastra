"""Pluggable AI client supporting Cloud OpenAI-compatible APIs, local HTTP servers, and mock mode."""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException

from aastra.config import Settings
from aastra.formatting import format_npr
from aastra.schemas import ExtractedBillData, ExtractedBillLineItem

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_inventory",
            "description": "Check live inventory quantities for a specific item or all items.",
            "parameters": {
                "type": "object",
                "properties": {"item_query": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_inventory",
            "description": "Search Inventory Items by name, SKU, category, or supplier.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_low_stock_alerts",
            "description": "List active low-stock, bill discrepancy, and Udharo alerts.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer_space",
            "description": "Look up a customer's Udharo balance and purchase history, or all customers.",
            "parameters": {
                "type": "object",
                "properties": {"customer_name": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_financial_summary",
            "description": "Summarize confirmed revenue, expenses, net profit, and Udharo receivable.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_loan_readiness",
            "description": "Compute the factory's NPR Loan-Readiness Report, Record Hygiene Score, tier (Bronze/Silver/Gold), and eligible credit estimate.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_business_pulse",
            "description": "Get prioritized Business Pulse suggestions from live low stock, Udharo, discrepancies, and top movers.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "research_supplier_prices",
            "description": "Compare local Nepal Supplier Catalog reorder prices and NPR cost estimates for an item.",
            "parameters": {
                "type": "object",
                "properties": {"item": {"type": "string"}},
                "required": ["item"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_sale",
            "description": "Stage a Pending Action to record a paid, partial, or Udharo customer sale.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string"},
                    "item_name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "payment_status": {"type": "string", "enum": ["paid", "udharo", "partial"]},
                    "paid_amount": {"type": "number"},
                },
                "required": ["customer_name", "item_name", "quantity", "payment_status"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_payment",
            "description": "Stage a Pending Action to record a customer Udharo payment in NPR.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string"},
                    "amount": {"type": "number"},
                },
                "required": ["customer_name", "amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_stock",
            "description": "Stage a Pending Action to increase, reduce, or set an item's stock quantity.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string"},
                    "delta": {"type": "number"},
                    "new_quantity": {"type": "number"},
                },
                "required": ["item_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "draft_message",
            "description": "Stage a Pending Action to send a WhatsApp, Email, or local message.",
            "parameters": {
                "type": "object",
                "properties": {
                    "channel": {"type": "string", "enum": ["whatsapp", "email", "local"]},
                    "recipient_name": {"type": "string"},
                    "recipient_contact": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["channel", "recipient_name", "body"],
            },
        },
    },
]


@dataclass(frozen=True)
class ToolDecision:
    """Normalized decision returned by any configured AI provider."""

    tool_name: str | None
    arguments: dict[str, Any] = field(default_factory=dict)
    direct_reply: str | None = None


def _match_inventory_item(
    message: str, inventory_items: list[dict[str, Any]]
) -> dict[str, Any] | None:
    lowered = message.lower()
    best_item: dict[str, Any] | None = None
    best_score = 0

    for item in inventory_items:
        name = str(item["name"]).lower()
        sku = str(item["sku"]).lower()
        if name in lowered or sku in lowered:
            return item

        tokens = [tok for tok in re.findall(r"[a-z0-9]+", name) if len(tok) >= 3]
        score = sum(1 for tok in tokens if tok in lowered)
        if score > best_score:
            best_score = score
            best_item = item

    return best_item if best_score > 0 else None


def _match_customer(message: str, customers: list[dict[str, Any]]) -> dict[str, Any] | None:
    lowered = message.lower()
    # Check longest customer names first so full names beat single-word overlaps.
    for customer in sorted(customers, key=lambda c: len(str(c["name"])), reverse=True):
        name = str(customer["name"]).lower()
        if name and name in lowered:
            return customer
        first_word = name.split()[0] if name.split() else ""
        if len(first_word) >= 4 and re.search(rf"\b{re.escape(first_word)}\b", lowered):
            return customer
    return None


def _extract_numbers(text: str) -> list[float]:
    matches = re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", text)
    values: list[float] = []
    for raw in matches:
        try:
            values.append(float(raw.replace(",", "")))
        except ValueError:
            continue
    return values


def _extract_json_tool_fallback(content: str) -> ToolDecision | None:
    """Parse JSON-formatted tool calls emitted in plain text by local models."""
    stripped = content.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    candidate = fence_match.group(1) if fence_match else stripped
    if not candidate.startswith("{"):
        return None
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    tool_name = parsed.get("tool") or parsed.get("tool_name") or parsed.get("name")
    arguments = parsed.get("arguments") or {}
    if isinstance(tool_name, str) and isinstance(arguments, dict):
        return ToolDecision(tool_name=tool_name, arguments=arguments)
    return None


def _mock_decide(
    message: str,
    *,
    inventory_items: list[dict[str, Any]],
    customers: list[dict[str, Any]],
) -> ToolDecision:
    """Deterministic zero-key intent parser for mock mode and automated tests."""
    lowered = message.lower().strip()
    matched_customer = _match_customer(message, customers)
    matched_item = _match_inventory_item(message, inventory_items)
    numbers = _extract_numbers(message)

    # 1. Message drafting intent (WhatsApp / Email / Local)
    if any(
        kw in lowered
        for kw in ("whatsapp", "email", "send a message", "send message", "draft a ", "draft message", "message to")
    ):
        channel = "local"
        if "whatsapp" in lowered:
            channel = "whatsapp"
        elif "email" in lowered or "mail" in lowered:
            channel = "email"

        recipient_name = "Factory Contact"
        recipient_contact = ""
        if matched_customer is not None:
            recipient_name = str(matched_customer["name"])
            recipient_contact = str(matched_customer.get("phone", ""))
        elif matched_item is not None:
            recipient_name = str(matched_item["supplier_name"])
            recipient_contact = str(matched_item.get("supplier_contact", ""))
        else:
            for item in inventory_items:
                sup_name = str(item["supplier_name"])
                if sup_name.lower() in lowered:
                    recipient_name = sup_name
                    recipient_contact = str(item["supplier_contact"])
                    break

        if "udharo" in lowered or "remind" in lowered or "balance" in lowered or "payment" in lowered:
            balance = float(matched_customer["udharo_balance"]) if matched_customer else 0.0
            subject = f"Udharo Reminder for {recipient_name}"
            body = (
                f"Namaste {recipient_name}, this is a polite reminder regarding your open Udharo "
                f"balance of {format_npr(balance)}. Please let us know when you can settle it."
                if balance > 0
                else f"Namaste {recipient_name}, thank you for doing business with our factory."
            )
        elif matched_item is not None:
            subject = f"Restock Order Inquiry: {matched_item['name']}"
            body = (
                f"Namaste {recipient_name}, we would like to reorder {matched_item['name']} "
                f"for our factory inventory. Please confirm availability and NPR pricing."
            )
        else:
            subject = f"Factory Update for {recipient_name}"
            body = f"Namaste {recipient_name}, following up from our factory operations desk."

        return ToolDecision(
            tool_name="draft_message",
            arguments={
                "channel": channel,
                "recipient_name": recipient_name,
                "recipient_contact": recipient_contact,
                "subject": subject,
                "body": body,
            },
        )

    # 2. Sale logging intent (paid / partial / udharo)
    sale_verbs = ("took", "bought", "purchased", "sold", "picked up", "ordered")
    is_sale = any(verb in lowered for verb in sale_verbs) and matched_item is not None and len(numbers) >= 1
    if is_sale and matched_item is not None:
        name_match = re.match(
            r"^\s*([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})\s+(?:took|bought|purchased|ordered|picked)",
            message,
        )
        extracted_name = name_match.group(1).strip() if name_match else ""
        if extracted_name and (
            matched_customer is None
            or len(extracted_name) > len(str(matched_customer["name"]))
        ):
            customer_name = extracted_name
        elif matched_customer is not None:
            customer_name = str(matched_customer["name"])
        else:
            customer_name = extracted_name or "Walk-in Customer"

        qty = numbers[0]
        paid_amount = 0.0
        if "partial" in lowered or (
            "paid" in lowered and ("udharo" in lowered or "credit" in lowered or "remaining" in lowered)
        ):
            payment_status = "partial"
            paid_amount = numbers[1] if len(numbers) >= 2 else 0.0
        elif any(kw in lowered for kw in ("udharo", "credit", "on tab", "pay later")):
            payment_status = "udharo"
        else:
            payment_status = "paid"

        return ToolDecision(
            tool_name="log_sale",
            arguments={
                "customer_name": customer_name,
                "item_name": str(matched_item["name"]),
                "quantity": qty,
                "payment_status": payment_status,
                "paid_amount": paid_amount,
            },
        )

    # 3. Customer Udharo payment intent
    payment_verbs = ("paid", "payment", "settled", "cleared", "returned")
    if (
        matched_customer is not None
        and any(verb in lowered for verb in payment_verbs)
        and len(numbers) >= 1
    ):
        return ToolDecision(
            tool_name="record_payment",
            arguments={
                "customer_name": str(matched_customer["name"]),
                "amount": numbers[0],
            },
        )

    # 4. Stock update intent
    if matched_item is not None and len(numbers) >= 1:
        if any(kw in lowered for kw in ("set ", "update ", "change ")) and " to " in lowered:
            return ToolDecision(
                tool_name="update_stock",
                arguments={
                    "item_name": str(matched_item["name"]),
                    "new_quantity": numbers[-1],
                },
            )
        if any(kw in lowered for kw in ("add ", "restock ", "increase ", "received ")):
            return ToolDecision(
                tool_name="update_stock",
                arguments={
                    "item_name": str(matched_item["name"]),
                    "delta": numbers[0],
                },
            )
        if any(kw in lowered for kw in ("reduce ", "remove ", "deduct ", "decrease ")):
            return ToolDecision(
                tool_name="update_stock",
                arguments={
                    "item_name": str(matched_item["name"]),
                    "delta": -numbers[0],
                },
            )

    # 5. Read-only queries
    if any(
        kw in lowered
        for kw in (
            "supplier price",
            "supplier prices",
            "compare supplier",
            "compare price",
            "compare prices",
            "wholesale price",
            "cheaper supplier",
            "supplier research",
            "supplier catalog",
            "where to reorder",
            "where should i reorder",
            "reorder cost",
            "reorder price",
        )
    ):
        if matched_item is not None:
            query_item = str(matched_item["name"])
        else:
            for_match = re.search(r"\bfor\s+([a-zA-Z0-9][a-zA-Z0-9\s\-&]{1,60})", message)
            query_item = for_match.group(1).strip(" ?.,!") if for_match else message.strip()
        return ToolDecision(
            tool_name="research_supplier_prices",
            arguments={"item": query_item},
        )

    if any(
        kw in lowered
        for kw in (
            "business pulse",
            "suggestion",
            "focus on",
            "priorit",
            "what should i do",
            "recommend",
            "top selling",
            "top mover",
            "best selling",
            "advice",
        )
    ):
        return ToolDecision(tool_name="get_business_pulse", arguments={})

    if any(kw in lowered for kw in ("alert", "low stock", "running out", "reorder", "discrepancy")):
        return ToolDecision(tool_name="get_low_stock_alerts", arguments={})

    if matched_item is not None:
        return ToolDecision(
            tool_name="get_inventory",
            arguments={"item_query": str(matched_item["name"])},
        )

    if matched_customer is not None or any(kw in lowered for kw in ("udharo", "owe", "owes", "customer")):
        return ToolDecision(
            tool_name="get_customer_space",
            arguments={"customer_name": str(matched_customer["name"])} if matched_customer else {},
        )

    if any(
        kw in lowered
        for kw in (
            "loan",
            "loan readiness",
            "eligible credit",
            "credit tier",
            "credit limit",
            "credit score",
            "hygiene score",
            "record hygiene",
            "gold tier",
            "silver tier",
            "bronze tier",
            "borrow",
            "financing",
        )
    ):
        return ToolDecision(tool_name="get_loan_readiness", arguments={})

    if any(kw in lowered for kw in ("revenue", "profit", "expense", "finance", "financial")):
        return ToolDecision(tool_name="get_financial_summary", arguments={})

    if any(kw in lowered for kw in ("stock", "inventory", "how many", "items")):
        return ToolDecision(tool_name="get_inventory", arguments={})

    return ToolDecision(
        tool_name=None,
        direct_reply=(
            "I can check live stock, alerts, and customer Udharo, or prepare sales, payments, "
            "stock updates, and messages for your one-click confirmation."
        ),
    )


class AIClient:
    """Pluggable OpenAI-compatible AI client (cloud, local HTTP, or deterministic mock)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def decide(
        self,
        message: str,
        *,
        inventory_items: list[dict[str, Any]],
        customers: list[dict[str, Any]],
        system_context: str,
    ) -> ToolDecision:
        """Choose a tool call or direct reply using the configured AI provider."""
        if self._settings.llm_provider == "mock":
            return _mock_decide(
                message,
                inventory_items=inventory_items,
                customers=customers,
            )
        return self._call_openai_compatible(message, system_context=system_context)

    def _call_openai_compatible(self, message: str, *, system_context: str) -> ToolDecision:
        """Call a Cloud or Local OpenAI-compatible endpoint strictly as an HTTP client."""
        base_url = self._settings.llm_base_url.rstrip("/")
        url = f"{base_url}/chat/completions"

        request_body = {
            "model": self._settings.llm_model,
            "messages": [
                {"role": "system", "content": system_context},
                {"role": "user", "content": message},
            ],
            "tools": TOOL_SCHEMAS,
            "tool_choice": "auto",
            "temperature": 0.1,
        }

        headers = {"Content-Type": "application/json"}
        if self._settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self._settings.llm_api_key}"

        req = urllib.request.Request(
            url,
            data=json.dumps(request_body).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw_data = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError):
            return ToolDecision(
                tool_name=None,
                direct_reply=(
                    f"I could not reach the configured {self._settings.llm_provider} AI server "
                    "right now. Please check your connection or switch to mock mode."
                ),
            )

        try:
            payload = json.loads(raw_data)
            choice = payload["choices"][0]["message"]
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            return ToolDecision(
                tool_name=None,
                direct_reply="I received an unexpected response from the AI provider. Please try again.",
            )

        tool_calls = choice.get("tool_calls")
        if isinstance(tool_calls, list) and tool_calls:
            first_call = tool_calls[0]
            fn = first_call.get("function", {})
            fn_name = fn.get("name")
            raw_args = fn.get("arguments", "{}")
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                parsed_args = {}
            if isinstance(fn_name, str) and isinstance(parsed_args, dict):
                return ToolDecision(tool_name=fn_name, arguments=parsed_args)

        content = str(choice.get("content") or "").strip()
        fallback = _extract_json_tool_fallback(content)
        if fallback is not None:
            return fallback

        return ToolDecision(
            tool_name=None,
            direct_reply=content or "How can I help with your factory operations today?",
        )

    def extract_bill(
        self,
        *,
        file_bytes: bytes,
        filename: str,
        content_type: str,
    ) -> ExtractedBillData:
        """Stage 1 Vision extraction: extract structured paper Bill fields."""
        if self._settings.llm_provider == "mock":
            return _mock_extract_bill(file_bytes=file_bytes, filename=filename)
        return self._call_vision_extract_bill(
            file_bytes=file_bytes,
            content_type=content_type,
        )

    def _call_vision_extract_bill(
        self,
        *,
        file_bytes: bytes,
        content_type: str,
    ) -> ExtractedBillData:
        """Call the configured OpenAI-compatible Vision model to extract Bill JSON."""
        base_url = self._settings.llm_base_url.rstrip("/")
        url = f"{base_url}/chat/completions"

        mime = content_type if content_type.startswith("image/") else "image/png"
        encoded = base64.b64encode(file_bytes).decode("ascii")
        data_url = f"data:{mime};base64,{encoded}"

        prompt = (
            "Extract all fields from this Nepal supplier paper bill image and return ONLY "
            "a single valid JSON object with keys: vendor_name (string or null), "
            "bill_number (string or null), bill_date (YYYY-MM-DD string or null), "
            "line_items (array of objects with name, quantity, unit_price, printed_line_total), "
            "printed_subtotal (number or null), tax (number, default 0), "
            "printed_total (number or null). Do not recalculate math; report numbers exactly "
            "as printed on the paper bill."
        )

        request_body = {
            "model": self._settings.vision_model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            "temperature": 0.0,
        }

        headers = {"Content-Type": "application/json"}
        if self._settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self._settings.llm_api_key}"

        req = urllib.request.Request(
            url,
            data=json.dumps(request_body).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw_data = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError) as exc:
            raise HTTPException(
                status_code=502,
                detail=(
                    f"Could not reach the configured {self._settings.llm_provider} Vision model "
                    "to scan this bill."
                ),
            ) from exc

        try:
            payload = json.loads(raw_data)
            content = str(payload["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=502,
                detail="The Vision model returned an unreadable response for this bill.",
            ) from exc

        return _parse_extracted_bill_json(content)


def _to_optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned if cleaned else None


def _parse_extracted_bill_dict(parsed: dict[str, Any]) -> ExtractedBillData:
    raw_items = parsed.get("line_items")
    line_items: list[ExtractedBillLineItem] = []
    if isinstance(raw_items, list):
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            qty = _to_optional_float(entry.get("quantity"))
            unit_price = _to_optional_float(entry.get("unit_price"))
            printed_line_total = _to_optional_float(
                entry.get("printed_line_total")
                if "printed_line_total" in entry
                else entry.get("line_total", entry.get("total"))
            )
            line_items.append(
                ExtractedBillLineItem(
                    name=str(entry.get("name") or "").strip(),
                    quantity=qty if qty is not None else 0.0,
                    unit_price=unit_price if unit_price is not None else 0.0,
                    printed_line_total=printed_line_total,
                )
            )

    tax_val = _to_optional_float(parsed.get("tax"))
    return ExtractedBillData(
        vendor_name=_to_optional_str(parsed.get("vendor_name")),
        bill_number=_to_optional_str(parsed.get("bill_number")),
        bill_date=_to_optional_str(parsed.get("bill_date")),
        line_items=line_items,
        printed_subtotal=_to_optional_float(
            parsed.get("printed_subtotal")
            if "printed_subtotal" in parsed
            else parsed.get("subtotal")
        ),
        tax=tax_val if tax_val is not None else 0.0,
        printed_total=_to_optional_float(
            parsed.get("printed_total")
            if "printed_total" in parsed
            else parsed.get("total_amount", parsed.get("total"))
        ),
    )


def _parse_extracted_bill_json(content: str) -> ExtractedBillData:
    stripped = content.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    candidate = fence_match.group(1) if fence_match else stripped
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=502,
            detail="The Vision model did not return valid JSON for the uploaded bill.",
        ) from exc
    if not isinstance(parsed, dict):
        raise HTTPException(
            status_code=502,
            detail="The Vision model returned an unexpected bill structure.",
        )
    return _parse_extracted_bill_dict(parsed)


def _mock_extract_bill(*, file_bytes: bytes, filename: str) -> ExtractedBillData:
    """Deterministic zero-key Vision extraction for tests and offline demos."""
    # Allow tests or demos to supply an explicit JSON bill payload in mock mode.
    stripped_bytes = file_bytes.lstrip()
    if stripped_bytes.startswith(b"{"):
        try:
            parsed = json.loads(stripped_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            parsed = None
        if isinstance(parsed, dict) and (
            "vendor_name" in parsed or "line_items" in parsed or "printed_total" in parsed
        ):
            return _parse_extracted_bill_dict(parsed)

    lowered = filename.lower()

    if "duplicate_no_num" in lowered:
        return ExtractedBillData(
            vendor_name="CG Foods Wholesale Hub",
            bill_number=None,
            bill_date="2026-12-08",
            line_items=[
                ExtractedBillLineItem(
                    name="Wai Wai Chicken Noodles Carton",
                    quantity=20.0,
                    unit_price=520.0,
                    printed_line_total=10400.0,
                )
            ],
            printed_subtotal=10400.0,
            tax=0.0,
            printed_total=10400.0,
        )

    if "duplicate" in lowered:
        return ExtractedBillData(
            vendor_name="CG Foods Wholesale Hub",
            bill_number="BILL-CG-2026-019",
            bill_date="2026-12-08",
            line_items=[
                ExtractedBillLineItem(
                    name="Wai Wai Chicken Noodles Carton",
                    quantity=20.0,
                    unit_price=520.0,
                    printed_line_total=10400.0,
                )
            ],
            printed_subtotal=10400.0,
            tax=0.0,
            printed_total=10400.0,
        )

    if "missing" in lowered:
        return ExtractedBillData(
            vendor_name=None,
            bill_number=None,
            bill_date=None,
            line_items=[
                ExtractedBillLineItem(
                    name="Frooti Mango Pack",
                    quantity=10.0,
                    unit_price=95.0,
                    printed_line_total=950.0,
                )
            ],
            printed_subtotal=950.0,
            tax=0.0,
            printed_total=950.0,
        )

    if "clean" in lowered:
        return ExtractedBillData(
            vendor_name="Himalayan Beverage Distributors",
            bill_number="BILL-HBD-2026-099",
            bill_date="2026-12-16",
            line_items=[
                ExtractedBillLineItem(
                    name="Frooti Mango Pack",
                    quantity=20.0,
                    unit_price=95.0,
                    printed_line_total=1900.0,
                )
            ],
            printed_subtotal=1900.0,
            tax=0.0,
            printed_total=1900.0,
        )

    # Default realistic Nepal supplier bill matching the seeded flagged bill BILL-HBD-2026-041
    # (printed Rs. 12,500 vs computed Rs. 11,400, off by Rs. 1,100) with Smart Split items.
    return ExtractedBillData(
        vendor_name="Himalayan Beverage Distributors",
        bill_number="BILL-HBD-2026-041",
        bill_date="2026-12-14",
        line_items=[
            ExtractedBillLineItem(
                name="Frooti Mango Pack",
                quantity=100.0,
                unit_price=95.0,
                printed_line_total=10000.0,  # Intentional error: 100 * 95 = 9,500
            ),
            ExtractedBillLineItem(
                name="Real Apple Juice 1L",
                quantity=6.0,
                unit_price=210.0,
                printed_line_total=1260.0,
            ),
            ExtractedBillLineItem(
                name="Plastic Delivery Crate Deposit",
                quantity=2.0,
                unit_price=320.0,
                printed_line_total=640.0,
            ),
        ],
        printed_subtotal=11900.0,
        tax=0.0,
        printed_total=12500.0,  # Intentional error: computed 11,400 vs printed 12,500 (off by 1,100)
    )

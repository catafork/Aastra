"""Pluggable AI client supporting Cloud OpenAI-compatible APIs, local HTTP servers, and mock mode."""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Literal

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
            "description": (
                "Stage a Pending Action to record a customer sale. ALWAYS default payment_status "
                "to 'paid' (cash) unless the user explicitly writes 'on credit', 'unpaid', 'debt', "
                "or specifies a partial payment amount."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string"},
                    "item_name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "payment_status": {
                        "type": "string",
                        "enum": ["paid", "udharo", "partial"],
                        "default": "paid",
                    },
                    "paid_amount": {"type": "number"},
                },
                "required": ["customer_name", "item_name", "quantity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_payment",
            "description": "Stage a Pending Action to record a customer balance payment in NPR.",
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
            "name": "add_inventory_item",
            "description": (
                "Stage a Pending Action to add a brand-new Inventory Item that does not "
                "yet exist in the factory inventory."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit": {"type": "string"},
                    "selling_price": {"type": "number"},
                    "unit_cost": {"type": "number"},
                    "category": {"type": "string"},
                    "reorder_threshold": {"type": "number"},
                    "supplier_name": {"type": "string"},
                },
                "required": ["name", "quantity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_purchase",
            "description": (
                "Stage a Pending Action to record a supplier purchase (restock) and increment "
                "stock if the item matches existing inventory."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "vendor_name": {"type": "string"},
                    "item_name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "total_amount": {"type": "number"},
                    "unit_price": {"type": "number"},
                },
                "required": ["vendor_name", "total_amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_expense",
            "description": (
                "Stage a Pending Action to record a factory operating expense in NPR "
                "(e.g., electricity, rent, repair, delivery fuel)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "amount": {"type": "number"},
                    "vendor_name": {"type": "string"},
                },
                "required": ["description", "amount"],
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


_GENERIC_ITEM_STOPWORDS: frozenset[str] = frozenset(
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
        "display",
        "classic",
        "shipping",
        "hot",
        "and",
        "the",
    }
)


def _match_inventory_item(
    message: str, inventory_items: list[dict[str, Any]]
) -> dict[str, Any] | None:
    lowered = message.lower()
    message_words = set(re.findall(r"[a-z0-9]+", lowered))
    best_item: dict[str, Any] | None = None
    best_score = 0

    for item in inventory_items:
        name = str(item["name"]).lower()
        sku = str(item["sku"]).lower()
        if name in lowered or sku in lowered:
            return item

        tokens = [
            tok
            for tok in re.findall(r"[a-z0-9]+", name)
            if len(tok) >= 3 and tok not in _GENERIC_ITEM_STOPWORDS
        ]
        score = sum(1 for tok in tokens if tok in message_words)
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

    # 1b. Supplier purchase intent ("we bought 10 boxes of tea from Metro Traders for 4500")
    we_purchase_match = re.match(
        r"^\s*(?:we|i)\s+(?:bought|purchased|ordered)\s+(.+)$",
        message,
        flags=re.IGNORECASE,
    )
    if (we_purchase_match or lowered.startswith("purchase ")) and len(numbers) >= 1:
        from_match = re.search(
            r"\bfrom\s+([A-Za-z0-9][A-Za-z0-9\s.&'-]{1,45}?)(?:\s+(?:for|at|worth)\b|[.!?]?$)",
            message,
            flags=re.IGNORECASE,
        )
        vendor_name = (
            from_match.group(1).strip()
            if from_match
            else (str(matched_item["supplier_name"]) if matched_item else "Local Supplier")
        )
        explicit_price_match = re.search(
            r"(?:for|worth|total|rs\.?|npr|₹)\s*(?:rs\.?|npr|₹)?\s*([\d,]+(?:\.\d+)?)",
            message,
            flags=re.IGNORECASE,
        )
        qty = numbers[0] if len(numbers) >= 2 else 1.0
        total_amount = (
            float(explicit_price_match.group(1).replace(",", ""))
            if explicit_price_match
            else numbers[-1]
        )
        item_name = str(matched_item["name"]) if matched_item else "Supplier Stock Purchase"
        return ToolDecision(
            tool_name="log_purchase",
            arguments={
                "vendor_name": vendor_name,
                "item_name": item_name,
                "quantity": qty,
                "total_amount": total_amount,
            },
        )

    # 1c. Factory operating expense intent ("paid 2400 for electricity bill", "add 650 shop repair expense")
    if (
        matched_customer is None
        and matched_item is None
        and len(numbers) >= 1
        and any(
            kw in lowered
            for kw in (
                "expense",
                "electricity",
                "rent",
                "repair",
                "utility",
                "fuel",
                "salary",
                "maintenance",
                "paid ",
            )
        )
        and not any(kw in lowered for kw in ("revenue", "profit", "summary", "financial"))
    ):
        desc = re.sub(
            r"\b(add|log|record|paid|pay|for|expense|rs\.?|npr|rupees?)\b",
            " ",
            message,
            flags=re.IGNORECASE,
        )
        desc = re.sub(r"\b\d[\d,]*(?:\.\d+)?\b", " ", desc)
        desc = re.sub(r"\s+", " ", desc).strip(" .,:;-") or "Factory Operating Expense"
        return ToolDecision(
            tool_name="log_expense",
            arguments={
                "description": desc[0].upper() + desc[1:],
                "amount": numbers[0],
                "vendor_name": desc[0].upper() + desc[1:],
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
            "paid" in lowered
            and any(kw in lowered for kw in ("udharo", "credit", "remaining", "rest", "debt", "unpaid"))
        ):
            payment_status = "partial"
            paid_amount = numbers[1] if len(numbers) >= 2 else 0.0
        elif any(kw in lowered for kw in ("udharo", "credit", "on tab", "pay later", "unpaid", "debt")):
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

    # 4. Stock update intent (existing inventory item)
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

    # 4b. Add brand-new inventory item intent ("Add 10 packets of biscuits to inventory")
    if (
        matched_item is None
        and len(numbers) >= 1
        and re.match(r"^\s*(?:add|create|new|stock|insert|register)\b", lowered)
    ):
        unit_words = (
            "packets|packet|packs|pack|boxes|box|cartons|carton|cases|case|"
            "pieces|piece|pcs|units|unit|sacks|sack|bags|bag|bottles|bottle|"
            "kg|kgs|liters|litres|grams|g|ml|l|jars|jar|cans|can|tins|tin"
        )
        new_item_match = re.search(
            rf"\b(\d+(?:\.\d+)?)\s+(?:({unit_words})\s+)?(?:of\s+)?([A-Za-z][A-Za-z0-9\s&'/-]{{1,60}})",
            message,
            flags=re.IGNORECASE,
        )
        if new_item_match:
            qty = float(new_item_match.group(1))
            unit = (new_item_match.group(2) or "units").strip().lower()
            raw_name = new_item_match.group(3).strip()
            price_val = 0.0
            price_match = re.search(
                r"\s+(?:at|for|price|@)\s*(?:rs\.?|npr|₹)?\s*([\d,]+(?:\.\d+)?)\b.*$",
                raw_name,
                flags=re.IGNORECASE,
            )
            if price_match:
                price_val = float(price_match.group(1).replace(",", ""))
                raw_name = raw_name[: price_match.start()].strip()
            raw_name = re.sub(
                r"\s+(?:to|into|in)\s+(?:the\s+)?(?:inventory|stock|warehouse|catalog)\b.*$",
                "",
                raw_name,
                flags=re.IGNORECASE,
            ).strip(" .,:;-")
            if len(raw_name) >= 2:
                clean_name = " ".join(w.capitalize() for w in raw_name.split())
                return ToolDecision(
                    tool_name="add_inventory_item",
                    arguments={
                        "name": clean_name,
                        "quantity": qty,
                        "unit": unit,
                        "selling_price": price_val,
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
            "I can check live stock, alerts, and customer balances, or record sales, payments, "
            "stock updates, and messages."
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

    def _post_json_with_fallback(
        self,
        url: str,
        headers: dict[str, str],
        body: dict[str, Any],
        *,
        timeout: int,
    ) -> str:
        """Send an OpenAI-compatible JSON request, retrying once with LLM_FALLBACK_MODEL on 429/503."""

        def _post(payload: dict[str, Any]) -> str:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes: bytes = resp.read()
                return raw_bytes.decode("utf-8")

        try:
            return _post(body)
        except urllib.error.HTTPError as exc:
            fallback_model = self._settings.llm_fallback_model.strip()
            if (
                exc.code in (429, 503)
                and fallback_model
                and fallback_model != str(body.get("model", "")).strip()
            ):
                retry_body = dict(body)
                retry_body["model"] = fallback_model
                return _post(retry_body)
            raise

    def _call_openai_compatible(self, message: str, *, system_context: str) -> ToolDecision:
        """Call a Cloud or Local OpenAI-compatible endpoint strictly as an HTTP client."""
        if self._settings.llm_provider == "cloud" and not self._settings.llm_api_key.strip():
            return ToolDecision(
                tool_name=None,
                direct_reply=(
                    "Cloud AI mode is enabled, but LLM_API_KEY is empty in backend/.env. "
                    "Add your API key and restart the server, or set LLM_PROVIDER=mock."
                ),
            )

        base_url = self._settings.llm_base_url.rstrip("/")
        url = f"{base_url}/chat/completions"

        request_body: dict[str, Any] = {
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

        try:
            raw_data = self._post_json_with_fallback(url, headers, request_body, timeout=30)
        except urllib.error.HTTPError as exc:
            err_detail = ""
            try:
                err_detail = exc.read().decode("utf-8", errors="ignore")[:240]
            except OSError:
                err_detail = ""
            # Some OpenAI-compatible gateways reject explicit tool_choice; retry once without it.
            if exc.code == 400 and "tool_choice" in err_detail.lower():
                fallback_body = dict(request_body)
                fallback_body.pop("tool_choice", None)
                try:
                    raw_data = self._post_json_with_fallback(
                        url, headers, fallback_body, timeout=30
                    )
                except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
                    return ToolDecision(
                        tool_name=None,
                        direct_reply=(
                            f"The {self._settings.llm_provider} AI provider rejected the request "
                            f"(HTTP {exc.code}). Check LLM_MODEL and LLM_BASE_URL in backend/.env."
                        ),
                    )
            else:
                hint = (
                    "Check that your LLM_API_KEY in backend/.env is valid."
                    if exc.code in (401, 403)
                    else (
                        "Rate limit reached on your AI provider. Wait a moment and try again."
                        if exc.code == 429
                        else (
                            "Your AI provider is temporarily unavailable. Please try again in a moment."
                            if exc.code == 503
                            else "Check LLM_MODEL and LLM_BASE_URL in backend/.env."
                        )
                    )
                )
                return ToolDecision(
                    tool_name=None,
                    direct_reply=f"AI provider returned HTTP {exc.code}. {hint}",
                )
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
        if not _has_valid_image_magic(file_bytes):
            raise HTTPException(
                status_code=400,
                detail="This file is not a readable image. Please upload a clear PNG, JPG, or WEBP photo of the bill.",
            )
        if self._settings.llm_provider == "cloud" and not self._settings.llm_api_key.strip():
            raise HTTPException(
                status_code=400,
                detail="Cloud Vision AI is selected, but LLM_API_KEY is missing in backend/.env.",
            )

        base_url = self._settings.llm_base_url.rstrip("/")
        url = f"{base_url}/chat/completions"

        mime = content_type if content_type.startswith("image/") else "image/png"
        encoded = base64.b64encode(file_bytes).decode("ascii")
        data_url = f"data:{mime};base64,{encoded}"

        prompt = (
            "Extract all fields from this paper bill or receipt image and return ONLY "
            "a single valid JSON object with keys: vendor_name (string or null — store, supplier, or customer name), "
            "bill_number (string or null), bill_date (YYYY-MM-DD string or null), "
            "bill_type ('sale' if this is a customer sales receipt/bill of someone buying products, "
            "or 'purchase' if it is a supplier/wholesale restock invoice), "
            "line_items (array of objects with name, quantity, unit_price, printed_line_total), "
            "printed_subtotal (number or null), tax (number, default 0), "
            "printed_total (number or null). "
            "IMPORTANT: If a retail receipt line shows only an item name and a single price with no explicit quantity "
            "(for example 'WHOLE MILK 1 GALLON 3.99'), set quantity to 1, unit_price to that price, and printed_line_total to that price. "
            "Do not recalculate wrong totals; report printed_subtotal and printed_total exactly as printed."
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

        try:
            raw_data = self._post_json_with_fallback(url, headers, request_body, timeout=45)
        except urllib.error.HTTPError as exc:
            hint = (
                "Check your LLM_API_KEY in backend/.env."
                if exc.code in (401, 403)
                else f"Vision provider returned HTTP {exc.code}. Check VISION_MODEL in backend/.env."
            )
            raise HTTPException(status_code=502, detail=hint) from exc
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


def _has_valid_image_magic(file_bytes: bytes) -> bool:
    """Return True if file_bytes starts with a recognized image header."""
    if len(file_bytes) < 8:
        return False
    if file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if file_bytes.startswith(b"\xff\xd8\xff"):
        return True
    if file_bytes.startswith((b"GIF87a", b"GIF89a")):
        return True
    if len(file_bytes) >= 12 and file_bytes[:4] == b"RIFF" and file_bytes[8:12] == b"WEBP":
        return True
    return bool(file_bytes.startswith(b"BM"))


def _to_optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    cleaned = re.sub(r"(?:rs\.?|npr|₹|,)", "", str(value), flags=re.IGNORECASE).strip()
    if not cleaned:
        return None
    try:
        return float(cleaned)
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
            # Retail receipts often omit explicit qty/unit_price for single-unit lines (only printing item + total).
            # Preserve explicit negative values so validation still flags malformed negative lines.
            if printed_line_total is not None and printed_line_total > 0:
                if qty is None or qty == 0.0:
                    qty = 1.0
                if (unit_price is None or unit_price == 0.0) and qty > 0:
                    unit_price = round(printed_line_total / qty, 2)
            elif qty is None and unit_price is not None and unit_price > 0:
                qty = 1.0

            line_items.append(
                ExtractedBillLineItem(
                    name=str(entry.get("name") or "").strip(),
                    quantity=qty if qty is not None else 0.0,
                    unit_price=unit_price if unit_price is not None else 0.0,
                    printed_line_total=printed_line_total,
                )
            )

    raw_bill_type = str(parsed.get("bill_type") or "purchase").strip().lower()
    bill_type: Literal["purchase", "sale"] = "sale" if raw_bill_type == "sale" else "purchase"
    tax_val = _to_optional_float(parsed.get("tax"))
    return ExtractedBillData(
        vendor_name=_to_optional_str(parsed.get("vendor_name")),
        bill_number=_to_optional_str(parsed.get("bill_number")),
        bill_date=_to_optional_str(parsed.get("bill_date")),
        bill_type=bill_type,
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
            vendor_name="Himalayan Beverage Distributors",
            bill_number=None,
            bill_date="2026-12-13",
            line_items=[
                ExtractedBillLineItem(
                    name="Frooti Pack",
                    quantity=20.0,
                    unit_price=95.0,
                    printed_line_total=1900.0,
                )
            ],
            printed_subtotal=1900.0,
            tax=0.0,
            printed_total=1900.0,
        )

    if "duplicate" in lowered:
        return ExtractedBillData(
            vendor_name="Himalayan Beverage Distributors",
            bill_number="BILL-HBD-2026-019",
            bill_date="2026-12-13",
            line_items=[
                ExtractedBillLineItem(
                    name="Frooti Pack",
                    quantity=20.0,
                    unit_price=95.0,
                    printed_line_total=1900.0,
                )
            ],
            printed_subtotal=1900.0,
            tax=0.0,
            printed_total=1900.0,
        )

    if "missing" in lowered:
        return ExtractedBillData(
            vendor_name=None,
            bill_number=None,
            bill_date=None,
            line_items=[
                ExtractedBillLineItem(
                    name="Frooti Pack",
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
                    name="Frooti Pack",
                    quantity=20.0,
                    unit_price=95.0,
                    printed_line_total=1900.0,
                )
            ],
            printed_subtotal=1900.0,
            tax=0.0,
            printed_total=1900.0,
        )

    # Explicit demo/test fixture filenames return a sample Nepal supplier bill with a math error
    # (printed Rs. 12,500 vs computed Rs. 11,580) and Smart Split matched + unmatched items.
    demo_fixture_names = ("supplier_bill", "demo_bill", "sample_bill", "bill_a", "bill_b")
    if any(token in lowered for token in demo_fixture_names):
        return ExtractedBillData(
            vendor_name="Himalayan Beverage Distributors",
            bill_number="BILL-HBD-2026-041",
            bill_date="2026-12-14",
            line_items=[
                ExtractedBillLineItem(
                    name="Frooti Pack",
                    quantity=100.0,
                    unit_price=95.0,
                    printed_line_total=10000.0,  # Intentional error: 100 * 95 = 9,500
                ),
                ExtractedBillLineItem(
                    name="Cooking Oil",
                    quantity=6.0,
                    unit_price=240.0,
                    printed_line_total=1440.0,
                ),
                ExtractedBillLineItem(
                    name="Plastic Delivery Crate Deposit",
                    quantity=2.0,
                    unit_price=320.0,
                    printed_line_total=640.0,
                ),
            ],
            printed_subtotal=12080.0,
            tax=0.0,
            printed_total=12500.0,  # Intentional error: computed 11,580 vs printed 12,500
        )

    if not _has_valid_image_magic(file_bytes):
        raise HTTPException(
            status_code=400,
            detail=(
                "Could not read this file as a valid bill image. Please upload a clear "
                "PNG, JPG, or WEBP photo of the paper bill."
            ),
        )

    raise HTTPException(
        status_code=400,
        detail=(
            "Offline mock mode cannot read real bill photos. Add your Cloud AI key in "
            "backend/.env (LLM_PROVIDER=cloud) and restart to scan real paper bills."
        ),
    )

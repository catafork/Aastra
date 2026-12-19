"""Parse explicit shop commands against current names and units before using cloud AI."""

from __future__ import annotations

import re
from typing import Any

from aastra.formatting import line_total
from aastra.services.ai_client import ToolDecision


def key(value: str) -> str:
    return " ".join(value.casefold().split())


def candidates(items: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    term = key(query)
    if not term:
        return []
    exact = [i for i in items if term in (key(i["sku"]), key(i["name"]))]
    if exact:
        return exact
    return [i for i in items if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", key(i["name"]))]


def clarify(text: str) -> ToolDecision:
    return ToolDecision(tool_name=None, direct_reply=text)


NUMBER = r"(?:\d[\d,]*(?:\.\d{1,2})?)"
MONEY = rf"(?:(?:rs\.?|npr|रु|₹)\s*)?({NUMBER})"
UNITS = r"dozens?|dz|pcs?|pieces?|units?|packets?|packs?|boxes|box|cartons?|bags?|sacks?|bottles?|cases?|kg[s]?|grams?|g|litres?|liters?|ml|l|rolls?|jars?|cans?|tins?"


def unit_key(unit: str) -> str:
    value = key(unit).removesuffix("s")
    return {
        "pc": "piece",
        "unit": "piece",
        "dz": "dozen",
        "boxe": "box",
        "packet": "pack",
        "liter": "l",
        "litre": "l",
        "gram": "g",
    }.get(value, value)


def local_command(
    message: str, items: list[dict[str, Any]], customers: list[dict[str, Any]]
) -> ToolDecision | None:
    text = " ".join(message.split()).strip(" .!?")
    # Normalize common word orders without guessing a missing item or customer.
    reordered = re.fullmatch(
        rf"(.+?) (bought|purchased|took) (.+?) (?:at |in )?({NUMBER}) (?:quantity|qty)",
        text,
        re.IGNORECASE,
    )
    if reordered:
        text = f"{reordered[1]} {reordered[2]} {reordered[4]} {reordered[3]}"
    sold = re.fullmatch(
        rf"(?:(?:we|i) )?sold ({NUMBER}) (.+?) to (.+?)( on (?:udharo|credit))?",
        text,
        re.IGNORECASE,
    )
    if sold:
        text = f"{sold[3]} bought {sold[1]} {sold[2]}{sold[4] or ''}"
    stock = re.fullmatch(
        r"(?:how many|how much)(?: (?:"
        + UNITS
        + r") of)? (.+?) (?:do we have|are left|in stock)(?: left)?",
        text,
        re.IGNORECASE,
    )
    if stock:
        return ToolDecision("get_inventory", {"item_query": stock[1]})
    if re.match(
        r"^(?:what|how|has|did|when|who|if|can|show|list)\b", text, re.IGNORECASE
    ) or message.endswith("?"):
        for customer in sorted(customers, key=lambda c: -len(c["name"])):
            if re.search(r"(?<!\w)" + re.escape(customer["name"]) + r"(?!\w)", text, re.IGNORECASE):
                return ToolDecision("get_customer_space", {"customer_name": customer["name"]})
    if re.match(r"^(?:send|draft|email|whatsapp|message)\b", text, re.IGNORECASE):
        return None
    payment = re.fullmatch(
        rf"(.+?) (?:paid|settled) {MONEY}(?: rupees)?(?: (?:towards?|for) (?:his |her |their )?(?:udharo|credit|debt))?",
        text,
        re.IGNORECASE,
    )
    if (
        payment
        and not re.search(
            r"\b(?:bought|buy|buys|purchased|took|ordered|picked up)\b", payment[1], re.IGNORECASE
        )
        and key(payment[1]) not in ("i", "we")
    ):
        return ToolDecision("record_payment", {"customer_name": payment[1], "amount": payment[2]})
    sale = re.fullmatch(
        rf"(.+?) (?:bought|buys?|purchased|took|picked up|ordered) ({NUMBER}) (.+)",
        text,
        re.IGNORECASE,
    )
    if sale and key(sale[1]) not in ("i", "we"):
        buyer, amount, tail = sale.groups()
        if re.match(
            r"^(?:what|how|has|did|when|who|if|can|show|list)\b", buyer, re.IGNORECASE
        ) or message.rstrip().endswith("?"):
            return clarify("Please give the customer name to check their transactions.")
        paid = re.search(rf"\bpaid\s+{MONEY}\b", tail, re.IGNORECASE)
        credit = re.search(
            r"\b(?:udharo|credit|on tab|pay later|debt|unpaid)\b", tail, re.IGNORECASE
        )
        product = re.split(
            r"\s+(?:and )?(?:on |in |with |as )?(?:partial(?:ly)?|paid|cash|udharo|credit|tab|pay later|debt|unpaid)\b",
            tail,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" ,")
        unit = re.match(rf"({UNITS}) (?:of )?(.+)$", product, re.IGNORECASE)
        query = unit[2] if unit else product
        query = re.sub(r"^of ", "", query, flags=re.IGNORECASE)
        query = re.sub(r" from (?:us|me)$", "", query, flags=re.IGNORECASE)
        matches = candidates(items, query)
        if len(matches) != 1:
            if matches:
                return clarify(
                    "Which item? "
                    + ", ".join(i["name"] for i in matches[:5])
                    + ". Please repeat the sale with its SKU."
                )
            return clarify(
                f"I couldn't find {query}. Check the name or SKU in Stock. Nothing was saved."
            )
        item = matches[0]
        qty = float(amount.replace(",", ""))
        stored = unit_key(item["unit"])
        if unit and unit_key(unit[1]) != stored:
            if unit_key(unit[1]) == "dozen" and stored in {
                "piece",
                "pack",
                "box",
                "carton",
                "bag",
                "bottle",
                "case",
                "roll",
                "jar",
                "can",
                "tin",
                "sack",
            }:
                qty *= 12
            else:
                return clarify(
                    f"{item['name']} is stocked in {item['unit']}. Please enter the quantity in that unit."
                )
        if not 0 < qty <= 1_000_000_000:
            return clarify("Please check the quantity.")
        total = line_total(qty, item["selling_price"])
        cash = float(paid[1].replace(",", "")) if paid else 0.0
        if paid and cash > total:
            return clarify(
                "Payment exceeds the sale total. Check the paid amount and selling price."
            )
        if "partial" in tail.lower() and not paid:
            return clarify("Please include the paid amount in the sale.")
        status = "udharo" if credit else "paid"
        if paid:
            status = "paid" if cash == total else "partial" if cash else "udharo"
        return ToolDecision(
            "log_sale",
            {
                "customer_name": buyer,
                "item_name": item["sku"],
                "quantity": qty,
                "payment_status": status,
                "paid_amount": cash,
            },
        )

    expense = re.fullmatch(rf"(?:we |i )?paid {MONEY} for (.+)", text, re.IGNORECASE)
    if expense:
        return ToolDecision("log_expense", {"description": expense[2], "amount": expense[1]})
    purchase = re.fullmatch(
        rf"(?:we|i) (?:bought|purchased) ({NUMBER}) (?:({UNITS}) )?(?:of )?(.+?) from (.+?) for {MONEY}",
        text,
        re.IGNORECASE,
    )
    if purchase:
        amount, measure, product_name, vendor, total_price = purchase.groups()
        matches = candidates(items, product_name)
        if len(matches) != 1:
            return clarify("Please use a unique SKU or add the new item in Stock first.")
        item = matches[0]
        if measure and unit_key(measure) != unit_key(item["unit"]):
            return clarify(f"Please use {item['unit']} for {item['name']}.")
        return ToolDecision(
            "log_purchase",
            {
                "vendor_name": vendor,
                "item_name": item["sku"],
                "quantity": amount,
                "total_amount": total_price,
            },
        )
    addition = re.fullmatch(
        rf"(?:add|create|restock) ({NUMBER}) (?:({UNITS}) )?(?:of )?(.+?)(?: (?:to|in|into) (?:the )?(?:inventory|stock))?(?: (?:at|@|price) {MONEY}(?: each)?)?",
        text,
        re.IGNORECASE,
    )
    if addition and not re.search(
        r"\b(?:expense|sale|purchase|income|bill|payment|for|cost)\b", text, re.IGNORECASE
    ):
        amount, measure, name, price = addition.groups()
        matches = candidates(items, name)
        if matches:
            if len(matches) != 1 or key(name) not in (
                key(matches[0]["name"]),
                key(matches[0]["sku"]),
            ):
                return clarify(
                    "Please use the full item name or SKU to restock. Use Stock to create a distinct variant."
                )
            item = matches[0]
            if measure and unit_key(measure) != unit_key(item["unit"]):
                return clarify(f"Please restock in {item['unit']}.")
            return ToolDecision("update_stock", {"item_name": item["sku"], "delta": amount})
        return ToolDecision(
            "add_inventory_item",
            {"name": name, "unit": measure or "units", "quantity": amount, "selling_price": price},
        )

    if re.search(
        r"\b(?:history|owe[sd]?|debt|balance|udharo|purchases|buy|bought|payments|paid|credit)\b",
        text,
        re.IGNORECASE,
    ) and not re.search(r"\d", text):
        for customer in sorted(customers, key=lambda c: -len(c["name"])):
            if re.search(r"(?<!\w)" + re.escape(customer["name"]) + r"(?!\w)", text, re.IGNORECASE):
                return ToolDecision("get_customer_space", {"customer_name": customer["name"]})
    if re.search(r"\b(?:low stock|reorder alerts)\b", text, re.IGNORECASE):
        return ToolDecision("get_low_stock_alerts")
    if re.search(r"\b(?:focus on today|business pulse|suggestions)\b", text, re.IGNORECASE):
        return ToolDecision("get_business_pulse")
    if re.search(r"\bloan readiness\b", text, re.IGNORECASE):
        return ToolDecision("get_loan_readiness")
    if re.fullmatch(
        r"(?:show (?:me )?)?(?:my )?(?:sales|cash ?flow|profit|financial summary|net balance)",
        text,
        re.IGNORECASE,
    ):
        return ToolDecision("get_financial_summary")
    if re.search(r"\b(?:stock|how many|selling price|how much)\b", text, re.IGNORECASE):
        found = [
            i
            for i in items
            if any(
                re.search(r"(?<!\w)" + re.escape(key(i[f])) + r"(?!\w)", key(text))
                for f in ("sku", "name")
            )
        ]
        if len(found) == 1 and not re.search(
            r"\b(?:set|add|update|remove|change|increase|reduce|decrease)\b", text, re.IGNORECASE
        ):
            return ToolDecision("get_inventory", {"item_query": found[0]["sku"]})
    return None

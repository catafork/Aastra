"""Parse explicit shop commands against current names and units before using cloud AI."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from aastra.formatting import line_total
from aastra.services.ai_client import ToolDecision

NUMBER = r"(?:\d[\d,]*(?:\.\d{1,2})?)"
MONEY = rf"(?:(?:rs\.?|npr|रु|₹)\s*)?({NUMBER})"
UNITS = (
    r"dozens?|dz|gallons?|gal|pcs?|pieces?|units?|packets?|packs?|boxes|box|"
    r"cartons?|bags?|sacks?|bottles?|cases?|kg[s]?|kilos?|grams?|g|"
    r"litres?|liters?|ltrs?|ml|l|rolls?|jars?|cans?|tins?"
)

_COUNTABLE_UNITS: frozenset[str] = frozenset(
    {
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
    }
)
_CONTAINER_FILLER_UNITS: frozenset[str] = frozenset(
    {"piece", "pack", "box", "bottle", "carton", "bag", "case"}
)
_STOP_TOKENS: frozenset[str] = frozenset({"of", "the", "a", "an", "and"})


def key(value: str) -> str:
    return " ".join(value.casefold().split())


def unit_key(unit: str) -> str:
    cleaned = key(unit)
    if cleaned in ("gal", "gallon", "gallons"):
        return "gallon"
    if cleaned in ("kg", "kgs", "kilo", "kilos"):
        return "kg"
    if cleaned in ("l", "ltr", "ltrs", "liter", "liters", "litre", "litres"):
        return "l"
    if cleaned in ("g", "gram", "grams"):
        return "g"
    if cleaned in ("pc", "pcs", "piece", "pieces", "unit", "units"):
        return "piece"
    if cleaned in ("dz", "dozen", "dozens"):
        return "dozen"
    if cleaned in ("box", "boxes"):
        return "box"
    if cleaned in ("pack", "packs", "packet", "packets"):
        return "pack"
    return cleaned.removesuffix("s")


def _stem(token: str) -> str:
    tok = token.casefold()
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("es") and tok[-3] in ("x", "s", "z", "h"):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _tokens(text: str) -> list[str]:
    return [tok for tok in re.findall(r"[a-z0-9]+", text.casefold()) if tok not in _STOP_TOKENS]


def _strip_container_and_trailing_unit(query: str) -> tuple[str, str | None]:
    """Strip leading container phrasing and optional trailing unit from a product query."""
    cleaned = " ".join(query.split()).strip(" ,.!?")
    cleaned = re.sub(r"^(?:of\s+)+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+from\s+(?:us|me)$", "", cleaned, flags=re.IGNORECASE)
    extracted_unit: str | None = None

    lead = re.match(rf"^({UNITS})\s+(?:of\s+)?(.+)$", cleaned, flags=re.IGNORECASE)
    if lead:
        extracted_unit = lead.group(1)
        cleaned = lead.group(2).strip()
        cleaned = re.sub(r"^(?:of\s+)+", "", cleaned, flags=re.IGNORECASE)

    # Strip a trailing unit word (e.g. "Whole Milk Gallon" -> "Whole Milk", unit="Gallon")
    trail = re.match(rf"^(.+?)\s+({UNITS})$", cleaned, flags=re.IGNORECASE)
    if trail:
        candidate_base = trail.group(1).strip()
        if candidate_base and extracted_unit is None:
            extracted_unit = trail.group(2)
            cleaned = candidate_base

    return cleaned, extracted_unit


def candidates(items: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """Match an item query against live SQLite inventory with noise stripping & fuzzy fallback."""
    raw_term = key(query)
    if not raw_term:
        return []

    stripped_raw, trailing_unit = _strip_container_and_trailing_unit(query)
    stripped_term = key(stripped_raw)
    terms_to_try = [raw_term]
    if stripped_term and stripped_term != raw_term:
        terms_to_try.append(stripped_term)

    # Tier 1: Exact SKU or item name match (raw or stripped of trailing unit).
    for term in terms_to_try:
        exact = [i for i in items if term in (key(i["sku"]), key(i["name"]))]
        if exact:
            return exact

    # Tier 2: Exact stemmed name match (e.g. "biscuit" -> "Biscuits").
    for term in terms_to_try:
        q_stems = [_stem(t) for t in _tokens(term)]
        if not q_stems:
            continue
        stemmed_exact = [
            i for i in items if [_stem(t) for t in _tokens(str(i["name"]))] == q_stems
        ]
        if stemmed_exact:
            return stemmed_exact

    # Tier 3: Whole-word / stemmed-token subset match (preserves ambiguity for e.g. "tea").
    for term in terms_to_try:
        q_tokens = _tokens(term)
        if not q_tokens:
            continue
        q_stems = [_stem(t) for t in q_tokens]
        matched: list[dict[str, Any]] = []
        for item in items:
            item_name_key = key(str(item["name"]))
            item_unit_key = unit_key(str(item.get("unit", "")))
            item_tokens = _tokens(item_name_key)
            item_stems = {_stem(t) for t in item_tokens}
            # Allow matching an item's unit token if the user included it in the phrase.
            item_stems_with_unit = item_stems | ({_stem(item_unit_key)} if item_unit_key else set())

            if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", item_name_key):
                matched.append(item)
                continue
            if all(qs in item_stems for qs in q_stems):
                matched.append(item)
                continue
            if (
                trailing_unit
                and all(qs in item_stems_with_unit for qs in q_stems)
                and any(qs in item_stems for qs in q_stems)
            ):
                # Require at least one real name token match, not only the unit word.
                matched.append(item)
        if matched:
            return matched

    # Tier 4: Fuzzy token matching for minor typos (e.g. "biscuts" -> "Biscuits", "frooty" -> "Frooti Pack").
    target_term = stripped_term or raw_term
    q_tokens = _tokens(target_term)
    if not q_tokens:
        return []

    scored: list[tuple[float, dict[str, Any]]] = []
    for item in items:
        item_tokens = _tokens(str(item["name"]))
        if not item_tokens:
            continue
        token_scores: list[float] = []
        all_tokens_close = True
        for q_tok in q_tokens:
            if len(q_tok) < 3:
                best = 1.0 if q_tok in item_tokens else 0.0
            else:
                q_s = _stem(q_tok)
                best = max(
                    max(
                        SequenceMatcher(None, q_tok, i_tok).ratio(),
                        SequenceMatcher(None, q_s, _stem(i_tok)).ratio(),
                    )
                    for i_tok in item_tokens
                )
            if best < 0.78:
                all_tokens_close = False
                break
            token_scores.append(best)
        if all_tokens_close and token_scores:
            scored.append((sum(token_scores) / len(token_scores), item))
            continue

        # Handle merged/split compound words like "waiwai" vs "wai wai".
        compact_q = "".join(q_tokens)
        compact_item = "".join(item_tokens)
        if len(compact_q) >= 4:
            ratio = SequenceMatcher(None, compact_q, compact_item).ratio()
            if ratio >= 0.82:
                scored.append((ratio, item))

    if not scored:
        return []
    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_score = scored[0][0]
    return [item for score, item in scored if best_score - score < 0.05]


def clarify(text: str) -> ToolDecision:
    return ToolDecision(tool_name=None, direct_reply=text)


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
        rf"(?:(?:we|i) )?sold ({NUMBER}) (.+?) to (.+?)((?: (?:and )?(?:on |in |with |as )?(?:paid\b.*|partial\b.*|udharo\b.*|credit\b.*|unpaid\b.*|debt\b.*|cash\b.*|rest\b.*))?)",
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
        rf"(.+?) (?:paid|settled) {MONEY}(?: rupees)?(?: (?:towards?|for) (?:his |her |their )?(?:udharo|credit|debt|balance(?: due)?))?",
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
        inline_price_match = re.search(
            rf"(?:\b(?:at|@|price)\s+|for\s+){MONEY}\s*(?:each|per\s+(?:{UNITS})|/({UNITS}))?\b",
            tail,
            re.IGNORECASE,
        )
        inline_unit_price: float | None = None
        if inline_price_match and not (paid and inline_price_match.start() == paid.start()):
            inline_unit_price = float(inline_price_match.group(1).replace(",", ""))
        product = re.split(
            r"\s+(?:and )?(?:at|@|for|price|on |in |with |as )?(?:partial(?:ly)?|paid|cash|udharo|credit|tab|pay later|debt|unpaid|rest\s+on)\b|\s+(?:at|@)\s+(?:rs\.?|npr|रु|₹)?\s*\d",
            tail,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" ,")
        query, spoken_unit = _strip_container_and_trailing_unit(product)
        matches = candidates(items, query)
        if len(matches) != 1:
            if matches:
                return clarify(
                    "Which item? "
                    + ", ".join(i["name"] for i in matches[:5])
                    + ". Please repeat the sale with its SKU."
                )
            qty_val = float(amount.replace(",", ""))
            status = "udharo" if credit else "paid"
            return ToolDecision(
                "log_sale",
                {
                    "customer_name": buyer,
                    "item_name": query,
                    "quantity": qty_val,
                    "unit": spoken_unit or "units",
                    "payment_status": status,
                    "paid_amount": float(paid[1].replace(",", "")) if paid else 0.0,
                    "inline_unit_price": inline_unit_price,
                    "item_not_found": True,
                },
            )
        item = matches[0]
        qty = float(amount.replace(",", ""))
        stored = unit_key(str(item["unit"]))
        if spoken_unit:
            spoken_key = unit_key(spoken_unit)
            if spoken_key != stored:
                if spoken_key == "dozen" and stored in _COUNTABLE_UNITS:
                    qty *= 12
                elif spoken_key == "piece" or (
                    spoken_key in _CONTAINER_FILLER_UNITS and stored in _COUNTABLE_UNITS
                ):
                    # Strip generic container/filler phrasing (e.g. "units of", "pieces of",
                    # "packets of", "boxes of") while preserving the item's true SQLite unit.
                    pass
                else:
                    return clarify(
                        f"{item['name']} is stocked in {item['unit']}. Please enter the quantity in that unit."
                    )
        if not 0 < qty <= 1_000_000_000:
            return clarify("Please check the quantity.")
        effective_price = (
            inline_unit_price
            if (inline_unit_price is not None and inline_unit_price > 0 and float(item["selling_price"]) <= 0)
            else float(item["selling_price"])
        )
        total = line_total(qty, effective_price)
        cash = float(paid[1].replace(",", "")) if paid else 0.0
        if paid and total > 0 and cash > total:
            return clarify(
                "Payment exceeds the sale total. Check the paid amount and selling price."
            )
        if "partial" in tail.lower() and not paid:
            return clarify("Please include the paid amount in the sale.")
        status = "udharo" if credit else "paid"
        if paid:
            status = "paid" if (total > 0 and cash == total) else "partial" if cash else "udharo"
        elif status == "paid":
            cash = total
        return ToolDecision(
            "log_sale",
            {
                "customer_name": buyer,
                "item_name": item["sku"],
                "quantity": qty,
                "payment_status": status,
                "paid_amount": cash,
                "inline_unit_price": inline_unit_price,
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
        if (
            measure
            and unit_key(measure) != unit_key(item["unit"])
            and (
                unit_key(measure) not in _CONTAINER_FILLER_UNITS
                or unit_key(item["unit"]) not in _COUNTABLE_UNITS
            )
        ):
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
    if re.search(
        r"\b(?:focus on today|business pulse|suggestions|business advice|business insights|how is my business|analyze my business|what should i do)\b",
        text,
        re.IGNORECASE,
    ):
        return ToolDecision("get_business_pulse")
    if re.search(r"\bloan readiness\b", text, re.IGNORECASE):
        return ToolDecision("get_loan_readiness")
    if re.search(
        r"\b(?:summary|report|overview|status|analyze|analysis|breakdown)\b.*\b(?:stock|inventory)\b|\b(?:stock|inventory)\b.*\b(?:summary|report|overview|status|analysis|breakdown)\b",
        text,
        re.IGNORECASE,
    ):
        return ToolDecision("get_inventory")
    if re.fullmatch(
        r"(?:show (?:me )?)?(?:my )?(?:sales|cash ?flow|profit|financial summary|net balance)",
        text,
        re.IGNORECASE,
    ) or re.search(
        r"\b(?:profit and cash ?flow|financial summary|profit summary|cash ?flow summary|analyze my profit|how is my profit)\b",
        text,
        re.IGNORECASE,
    ):
        return ToolDecision("get_financial_summary")
    if re.search(
        r"\b(?:stock|how many|selling price|how much|analyze|analysis|about|margin|profit on|check|status of|summary of|details? (?:of|on|for)|how is)\b",
        text,
        re.IGNORECASE,
    ):
        found = [
            i
            for i in items
            if any(
                re.search(r"(?<!\w)" + re.escape(key(i[f])) + r"(?!\w)", key(text))
                for f in ("sku", "name")
            )
        ]
        if len(found) == 1 and not re.search(
            r"\b(?:set|add|update|remove|change|increase|reduce|decrease|sold|sell|bought|buy|restock|compare|supplier|quote)\b",
            text,
            re.IGNORECASE,
        ):
            return ToolDecision("get_inventory", {"item_query": found[0]["sku"]})
    return None

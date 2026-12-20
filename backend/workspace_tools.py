"""Workspace tools exposing the Express ledger/inventory/parties data to the voice agent."""

from __future__ import annotations

from typing import Any, Callable

import requests

try:
    from . import config
    from .tools import ToolRegistry
except ImportError:
    import config
    from tools import ToolRegistry


class _WorkspaceClient:
    def __init__(self, owner_id_getter: Callable[[], str | None]) -> None:
        self._owner_id_getter = owner_id_getter

    def _owner(self) -> str:
        owner_id = self._owner_id_getter()
        if not owner_id:
            raise RuntimeError("No signed-in workspace is connected to the voice backend yet.")
        return owner_id

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        query = dict(params or {})
        query["owner_id"] = self._owner()
        resp = requests.get(f"{config.FRONTEND_API_URL}{path}", params=query, timeout=10)
        if resp.status_code != 200:
            raise RuntimeError(f"Workspace API HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = {**payload, "owner_id": self._owner()}
        resp = requests.post(f"{config.FRONTEND_API_URL}{path}", json=body, timeout=10)
        if resp.status_code >= 400:
            raise RuntimeError(f"Workspace API HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()


def register_workspace_tools(
    registry: ToolRegistry,
    owner_id_getter: Callable[[], str | None],
) -> None:
    """Register business-data tools (ledger, inventory, parties) for the AI agent."""
    client = _WorkspaceClient(owner_id_getter)

    def get_business_summary(period: str = "all") -> dict[str, Any]:
        return client.get("/api/voice/store/summary", {"period": period or "all"})

    def get_low_stock_items() -> dict[str, Any]:
        data = client.get("/api/voice/store/inventory", {"low_stock_only": 1})
        return {"items": data.get("items", [])}

    def search_inventory(query: str = "") -> dict[str, Any]:
        params = {"query": query} if (query or "").strip() else None
        data = client.get("/api/voice/store/inventory", params)
        return {"items": data.get("items", [])}

    def get_recent_ledger_entries(limit: int = 10, category: str = "") -> dict[str, Any]:
        params: dict[str, Any] = {"limit": int(limit or 10)}
        if (category or "").strip():
            params["category"] = category.strip()
        data = client.get("/api/voice/store/ledger", params)
        return {"entries": data.get("entries", [])}

    def get_parties(query: str = "", favorites_only: bool = False) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if (query or "").strip():
            params["query"] = query.strip()
        if favorites_only:
            params["favorites_only"] = 1
        data = client.get("/api/voice/store/parties", params or None)
        return {"parties": data.get("parties", [])}

    def record_ledger_entry(
        description: str,
        category: str,
        amount: float,
        party_name: str = "",
        party_role: str = "",
        date: str = "",
        item_name: str = "",
        units: int = 0,
        payment_status: str = "",
        paid_amount: float | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "description": description,
            "category": category,
            "amount": amount,
            "source": "Voice",
        }
        if (party_name or "").strip():
            payload["partyName"] = party_name.strip()
        if (party_role or "").strip():
            payload["partyRole"] = party_role.strip()
        if (date or "").strip():
            payload["date"] = date.strip()
        if (item_name or "").strip():
            payload["itemName"] = item_name.strip()
        if units:
            try:
                payload["units"] = int(units)
            except (TypeError, ValueError):
                pass
        if (payment_status or "").strip().lower() in ("paid", "udharo", "partial"):
            payload["paymentStatus"] = payment_status.strip().lower()
        if paid_amount is not None:
            try:
                payload["paidAmount"] = float(paid_amount)
            except (TypeError, ValueError):
                pass
        data = client.post("/api/voice/store/ledger", payload)
        return {
            "entry": data.get("entry"),
            "party": data.get("party"),
            "stockItem": data.get("stockItem"),
        }

    def add_inventory_item(
        name: str,
        sku: str = "",
        category: str = "",
        supplier: str = "",
        stock: int = 0,
        reorderAt: int = 5,
        unitPrice: float = 0,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": name,
            "stock": stock,
            "reorderAt": reorderAt,
            "unitPrice": unitPrice,
        }
        if (sku or "").strip():
            payload["sku"] = sku.strip()
        if (category or "").strip():
            payload["category"] = category.strip()
        if (supplier or "").strip():
            payload["supplier"] = supplier.strip()
        data = client.post("/api/voice/store/inventory", payload)
        return {"item": data.get("item")}

    def update_inventory_stock(
        item: str,
        stock: int | None = None,
        delta: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"item": item}
        if stock is not None:
            payload["stock"] = int(stock)
        if delta is not None:
            payload["delta"] = int(delta)
        data = client.post("/api/voice/store/inventory/stock", payload)
        return {"item": data.get("item")}

    def mark_party_favorite(name: str, role: str = "") -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name}
        if (role or "").strip():
            payload["role"] = role.strip()
        data = client.post("/api/voice/store/parties/favorite", payload)
        return {"party": data.get("party")}

    registry.register(
        name="get_business_summary",
        description=(
            "Get the shop's accounting summary (gross sales, sales returns, purchases, "
            "purchase returns, expenses, other income, net sales, gross profit, cash flow, "
            "entry count, low-stock count) for a time period."
        ),
        parameters={
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "enum": ["today", "week", "month", "all"],
                    "description": "Time period to summarize. Defaults to all.",
                }
            },
        },
        handler=get_business_summary,
    )
    registry.register(
        name="get_low_stock_items",
        description="List inventory products whose stock is at or below their reorder threshold.",
        parameters={"type": "object", "properties": {}},
        handler=get_low_stock_items,
    )
    registry.register(
        name="search_inventory",
        description=(
            "Search the shop's inventory by product name, SKU, category, or supplier. "
            "Returns matching products with current stock, reorder level, unit price, and supplier."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Product name, SKU, category or supplier to search for. Empty lists all products.",
                }
            },
        },
        handler=search_inventory,
    )
    registry.register(
        name="get_recent_ledger_entries",
        description="List recent ledger entries most recent first, optionally filtered by category.",
        parameters={
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Maximum entries to return (1-50)."},
                "category": {
                    "type": "string",
                    "enum": [
                        "Sale",
                        "Sales Return",
                        "Purchase",
                        "Purchase Return",
                        "Expense",
                        "Other Income",
                    ],
                    "description": "Optional category filter.",
                },
            },
        },
        handler=get_recent_ledger_entries,
    )
    registry.register(
        name="get_parties",
        description="List customers and retailers (suppliers), optionally filtered by name or favorites only.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional name to search for."},
                "favorites_only": {
                    "type": "boolean",
                    "description": "Only return starred favorite contacts.",
                },
            },
        },
        handler=get_parties,
    )
    registry.register(
        name="record_ledger_entry",
        description=(
            "Save a new ledger entry for the shop. Categories: Sale, Sales Return, Purchase, "
            "Purchase Return, Expense, Other Income. Use when the owner asks to record or log "
            "a sale, purchase, return, expense, or income. For Sale and Purchase entries, include "
            "item_name and units whenever a product and quantity are mentioned so stock updates "
            "automatically. Do not also call update_inventory_stock for the same transaction. "
            "For credit/udharo sales to a named customer, set payment_status to 'udharo' (or 'partial' with paid_amount)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "description": {"type": "string", "description": "Short description of the transaction."},
                "category": {
                    "type": "string",
                    "enum": [
                        "Sale",
                        "Sales Return",
                        "Purchase",
                        "Purchase Return",
                        "Expense",
                        "Other Income",
                    ],
                },
                "amount": {"type": "number", "description": "Amount in rupees."},
                "party_name": {"type": "string", "description": "Optional customer or supplier name."},
                "party_role": {
                    "type": "string",
                    "enum": ["Customer", "Retailer"],
                    "description": "Optional role for the party (Customer or Retailer).",
                },
                "date": {"type": "string", "description": "Optional date label, e.g. 20 Dec."},
                "item_name": {
                    "type": "string",
                    "description": (
                        "For Sale or Purchase entries: product name being sold or purchased. "
                        "Matches an existing stock item by name (or creates a new item on Purchase)."
                    ),
                },
                "units": {
                    "type": "integer",
                    "description": (
                        "For Sale or Purchase entries: quantity sold or purchased (packets, units, kg, etc.). "
                        "Stock is updated automatically."
                    ),
                },
                "payment_status": {
                    "type": "string",
                    "enum": ["paid", "udharo", "partial"],
                    "description": "Optional payment status for named-customer sales. Defaults to 'paid'.",
                },
                "paid_amount": {
                    "type": "number",
                    "description": "Amount paid upfront when payment_status is 'partial'.",
                },
            },
            "required": ["description", "category", "amount"],
        },
        handler=record_ledger_entry,
    )
    registry.register(
        name="add_inventory_item",
        description="Add a new product to the shop's inventory.",
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Product name."},
                "sku": {"type": "string", "description": "Optional SKU code."},
                "category": {"type": "string", "description": "Optional product category."},
                "supplier": {"type": "string", "description": "Optional supplier name."},
                "stock": {"type": "integer", "description": "Opening stock quantity."},
                "reorderAt": {"type": "integer", "description": "Low-stock reorder threshold."},
                "unitPrice": {"type": "number", "description": "Unit price in rupees."},
            },
            "required": ["name"],
        },
        handler=add_inventory_item,
    )
    registry.register(
        name="update_inventory_stock",
        description=(
            "Update stock quantity for an existing inventory product identified by name or SKU. "
            "Provide either the new absolute stock total or a delta to add/subtract. Use only "
            "when the owner explicitly asks to correct or adjust stock; Purchase entries "
            "recorded via record_ledger_entry already add purchased items to stock automatically."
        ),
        parameters={
            "type": "object",
            "properties": {
                "item": {"type": "string", "description": "Product name or SKU to update."},
                "stock": {"type": "integer", "description": "New total stock quantity."},
                "delta": {
                    "type": "integer",
                    "description": "Amount to add (positive) or subtract (negative) from current stock.",
                },
            },
            "required": ["item"],
        },
        handler=update_inventory_stock,
    )
    registry.register(
        name="mark_party_favorite",
        description="Star (mark as favorite) a customer or retailer by name. Creates the contact if new.",
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Customer or retailer name."},
                "role": {
                    "type": "string",
                    "enum": ["Customer", "Retailer"],
                    "description": "Optional role; defaults to Customer.",
                },
            },
            "required": ["name"],
        },
        handler=mark_party_favorite,
    )

# AASTRA Backend — Frontend Handoff & API Contract

> **Currency**: All monetary figures are in **NPR (`Rs.`)**.  
> **Local Base URL**: `http://localhost:8000`  
> **Interactive Docs**: `http://localhost:8000/docs` (Swagger UI) & `http://localhost:8000/redoc`  
> **CORS**: Permissive (`Access-Control-Allow-Origin: *`) for local frontend development across any localhost port.

---

## 1. Quick Start for Frontend Teammates

```bash
cd backend
cp .env.example .env      # Defaults to LLM_PROVIDER=mock (zero API keys needed)
uv sync --python 3.12
uv run uvicorn aastra.main:app --reload --port 8000
```

- On startup, the backend automatically initializes SQLite (`aastra.db`) and seeds realistic Nepal factory data (including **Ramesh**, **Frooti Mango Pack**, low-stock items, and a **Silver**-tier starting state).
- Calling `POST /api/demo/reset` wipes and restores the exact same starting state instantaneously.

---

## 2. Shared Response Conventions

### HUD States (`hud_state`)
Every key response includes `hud_state` so the frontend HUD animates consistently:
- `"idle"` — Normal resting state, system healthy.
- `"thinking"` — Optional client-side state while awaiting an AI response.
- `"awaiting_confirmation"` — A single **Pending Action** has been staged and needs 1-click Confirm or Cancel.
- `"success"` — A mutation or reset succeeded cleanly.
- `"alert"` — Active low-stock/discrepancy alert or structured error.

### Spoken Read-Aloud (`tts_text`)
Every key response includes a short, natural `tts_text` string in NPR (e.g., `"1,440 rupees"`), free of markdown symbols (`**`, `##`, `` ``` ``), ready to pass directly to browser Speech Synthesis (`window.speechSynthesis`).

### Structured Error Response
The backend never leaks raw 500 tracebacks. Every `4xx` or `5xx` error returns:

```json
{
  "error": "http_error | validation_error | conflict_error | internal_server_error",
  "detail": "Human-readable explanation",
  "status_code": 404,
  "hud_state": "alert",
  "tts_text": "Sorry, that request could not be completed."
}
```

---

## 3. Endpoint Index & Rollout Status

| Space / Area | Method & Path | Status |
|---|---|---|
| System Health | `GET /health` | **Live (Ticket 01)** |
| Demo Reset | `POST /api/demo/reset` | **Live (Ticket 01)** |
| Inventory Space | `GET /api/inventory` | **Live (Ticket 01)** |
| Active Alerts | `GET /api/alerts` | **Live (Ticket 01)** |
| Customers Space | `GET /api/customers` | **Live (Ticket 02)** |
| Customer Space Detail | `GET /api/customers/{customer_id}` | **Live (Ticket 02)** |
| Unified Global Search | `GET /api/search?q=...` | **Live (Ticket 02)** |
| AASTRA Brain Chat | `POST /api/chat` | **Live (Ticket 03)** |
| Voice Transcript Alias | `POST /api/voice` | **Live (Ticket 03)** |
| Confirm Pending Action | `POST /api/actions/{action_id}/confirm` | **Live (Ticket 03)** |
| Cancel Pending Action | `POST /api/actions/{action_id}/cancel` | **Live (Ticket 03)** |
| Messages Outbox | `GET /api/messages` | **Live (Ticket 03)** |
| Paper Bill Upload & Audit | `POST /api/bills/upload` | **Live (Ticket 04)** |
| Messy Stock Sheet Upload | `POST /api/inventory/upload-sheet` | **Live (Ticket 05)** |
| Business Pulse Suggestions | `GET /api/suggestions` | **Live (Ticket 06)** |
| Nepal Supplier Price Lookup | `GET /api/suppliers/research?item=...` | **Live (Ticket 06)** |
| Finance Transactions | `GET /api/transactions` | **Live (Ticket 07)** |
| NPR Loan-Readiness Report | `GET /api/finance/loan-readiness` | **Live (Ticket 07)** |

---

## 4. Live Endpoints (Ticket 01)

### `GET /health`
Reports SQLite connectivity and active AI provider/model configuration (never exposes API keys).

**Response `200 OK`:**
```json
{
  "status": "ok",
  "database": "connected",
  "llm_provider": "mock",
  "llm_model": "gemini-2.5-flash",
  "vision_model": "gemini-2.5-flash",
  "hud_state": "idle",
  "tts_text": "AASTRA is ready. The local database is connected and using the mock AI provider."
}
```

### `POST /api/demo/reset`
Wipes all SQLite tables, resets ID sequences, and re-seeds deterministic Nepal factory demo data (Silver tier, 10 Inventory Items, 4 Customers including Ramesh, 10 Transactions with 1 flagged bill, 6 active Alerts).

**Response `200 OK`:**
```json
{
  "status": "ok",
  "message": "Factory demo database reset to realistic Nepal starting state (Silver tier).",
  "seeded_counts": {
    "inventory_items": 10,
    "customers": 4,
    "transactions": 10,
    "alerts": 6
  },
  "starting_tier": "Silver",
  "hud_state": "success",
  "tts_text": "Demo factory data has been reset with 10 inventory items, 4 customers, and 6 active alerts."
}
```

### `GET /api/inventory`
Returns all **Inventory Items** grouped by category with computed `is_low_stock` (`quantity <= reorder_threshold`), stock valuation in NPR, and summary counts.

**Response `200 OK`:**
```json
{
  "summary": {
    "total_items": 10,
    "total_categories": 4,
    "low_stock_count": 4,
    "total_inventory_value_npr": 90050.0
  },
  "categories": [
    {
      "category": "Beverages",
      "item_count": 3,
      "low_stock_count": 1,
      "items": [
        {
          "id": 1,
          "sku": "BEV-001",
          "name": "Frooti Mango Pack",
          "category": "Beverages",
          "quantity": 48.0,
          "unit": "packs",
          "reorder_threshold": 20.0,
          "unit_cost": 95.0,
          "selling_price": 120.0,
          "supplier_name": "Himalayan Beverage Distributors",
          "supplier_contact": "+977-9801122334",
          "is_low_stock": false,
          "stock_value_npr": 4560.0,
          "updated_at": "2026-12-15T09:00:00Z"
        }
      ]
    }
  ],
  "hud_state": "alert",
  "tts_text": "Inventory loaded with 10 items across 4 categories. 4 items are currently low on stock."
}
```

### `GET /api/alerts`
Returns all active (unresolved) **Alerts** sorted by severity (`critical` -> `warning` -> `info`) and recency.

**Response `200 OK`:**
```json
{
  "summary": {
    "total_active": 6,
    "critical_count": 4,
    "warning_count": 2,
    "info_count": 0,
    "by_type": {
      "low_stock": 4,
      "bill_discrepancy": 1,
      "udharo_overdue": 1
    }
  },
  "alerts": [
    {
      "id": 5,
      "severity": "critical",
      "alert_type": "bill_discrepancy",
      "message": "Unresolved bill discrepancy on BILL-HBD-2026-041 from Himalayan Beverage Distributors: printed total Rs. 12,500 differs from computed Rs. 11,400 by Rs. 1,100.",
      "is_resolved": false,
      "created_at": "2026-12-14T18:05:00Z"
    }
  ],
  "hud_state": "alert",
  "tts_text": "You have 6 active alerts, including 4 critical and 2 warnings."
}
```

---

## 5. Live & Planned Endpoints (Tickets 02–07)

### Customers Space & Unified Search (Live — Ticket 02)

- **`GET /api/customers`**  
  Returns all **Customer Spaces** with each buyer's `udharo_balance`, `total_purchases`, `total_paid`, and factory-wide `total_udharo_receivable_npr`.
- **`GET /api/customers/{customer_id}`**  
  Returns one **Customer Space** (e.g., Ramesh) including Customer Space details, current `udharo_balance`, itemized purchase history, and payment history from `customer_ledger`.
- **`GET /api/search?q=<query>`**  
  Unified search across all four **Spaces** (`inventory`, `customers`, `suppliers`, `finance`), returning grouped matches in a single response.

### AASTRA Brain, 1-Click Confirmation Gate & Outbox (Live — Ticket 03)

- **`POST /api/chat`**  
  Request: `{ "message": "Ramesh took 12 packs of Frooti on udharo", "session_id": "default" }`  
  Response: `{ "reply": "...", "hud_state": "awaiting_confirmation", "tts_text": "...", "pending_action": { "id": 1, "action_type": "log_sale", "summary_text": "...", "diff_preview": {...}, "status": "pending" } | null, "customer_reminder": {...} | null }`
  - Read-only queries execute immediately (`pending_action: null`).
  - Mutating requests stage strictly **one Pending Action per turn** (`hud_state: "awaiting_confirmation"`).
- **`POST /api/voice`**  
  Request: `{ "transcript": "...", "session_id": "default" }`  
  Thin wrapper invoking the exact same AASTRA Brain pipeline as `POST /api/chat`.
- **`POST /api/actions/{action_id}/confirm`**  
  No request body required (strictly 1-click confirm). Executes atomically in SQLite, enforces the negative-stock guard (`409 Conflict` if stock dropped below required quantity), refreshes **Alerts**, and returns `{ "status": "confirmed", "action": {...}, "dashboard_state": {...}, "hud_state": "success", "tts_text": "..." }`.
- **`POST /api/actions/{action_id}/cancel`**  
  Marks the **Pending Action** `cancelled` with zero mutations to business tables.
- **`GET /api/messages`**  
  Returns drafted and sent Outbox messages across `whatsapp`, `email`, and `local` channels.

### Paper Bill Scanner & Smart Split (Live — Ticket 04)

- **`POST /api/bills/upload`** (`multipart/form-data` with `file` image: `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp`)  
  Runs Stage 1 Vision extraction + Stage 2 deterministic Python math auditor (`qty * unit_price`, subtotal, grand total `lines + tax` vs printed total, missing required fields, duplicate bill detection by `(vendor_name, bill_number)` with `(vendor_name, bill_date, total_amount)` fallback, and Smart Split matched vs unmatched items). Automatically stages a 1-click `record_bill` **Pending Action** using the corrected computed total and returns `{ "filename": "...", "extracted": {...}, "audit": {...}, "smart_split": { "matched_items": [...], "unmatched_items": [...] }, "pending_action": {...}, "hud_state": "awaiting_confirmation", "tts_text": "..." }`.  
  Confirming via `POST /api/actions/{action_id}/confirm` saves the corrected **Transaction** (updating a previously flagged bill in place when matched), increments matched **Inventory Items** without auto-creating new SKUs, resolves related `bill_discrepancy` and restocked `low_stock` **Alerts**, and returns fresh `dashboard_state` + `tts_text`.

### Messy Stock Sheet Importer (Live — Ticket 05)

- **`POST /api/inventory/upload-sheet`** (`multipart/form-data` with `file` `.csv` or `.xlsx`)  
  Cleans messy headers (including leading blank rows and title banners), unit strings (`"50 pcs"`, `"10 pcs/box"`), and NPR currency strings (`"Rs. 120"`, `"NPR 1,25,000"`). Deterministically flags invalid, SKU/name-mismatched, or duplicate rows (excluding broken rows from execution) and stages a single `bulk_update_stock` **Pending Action** with `UPDATE` (before/after) and `NEW_ITEM` previews, returning `{ "filename": "...", "file_type": "csv" | "xlsx", "detected_headers": {...}, "summary": {...}, "updates": [...], "new_items": [...], "flagged_rows": [...], "pending_action": {...} | null, "hud_state": "awaiting_confirmation" | "alert", "tts_text": "..." }`.  
  Confirming via `POST /api/actions/{action_id}/confirm` applies all valid updates and new items atomically in SQLite, refreshes low-stock **Alerts**, and returns fresh `dashboard_state` + `tts_text`.

### Business Pulse & Nepal Supplier Catalog (Live — Ticket 06)

- **`GET /api/suggestions`**  
  Returns prioritized, data-backed **Business Pulse** action cards (`bill_discrepancy`, `low_stock`, `udharo_collection`, `top_mover`) computed live from SQLite (`{ "generated_at": "...", "summary": {...}, "suggestions": [...], "hud_state": "alert" | "idle", "tts_text": "..." }`). The live **Business Pulse** is also injected into every `POST /api/chat` and `POST /api/voice` turn so AASTRA's advice stays grounded in real factory numbers.
- **`GET /api/suppliers/research?item=<name>`**  
  Queries the deterministic local Nepal **Supplier Catalog** with zero network dependency, persists the comparison to `research_logs`, and returns `{ "query": "...", "matched_inventory_item": {...} | null, "recommended_reorder_quantity": ..., "unit": "...", "current_unit_cost_npr": ... | null, "suppliers": [...], "best_option": {...}, "estimated_best_total_npr": ..., "potential_savings_npr": ..., "recommended_action": "...", "research_log_id": ..., "hud_state": "success", "tts_text": "..." }`.

### Finance Space & NPR Loan-Readiness Report (Live — Ticket 07)

- **`GET /api/transactions`** (optional query params: `tx_type=sale|purchase|expense|customer_payment`, `audit_status=verified|flagged|corrected`)  
  Returns confirmed **Transactions** (`{ "summary": { "total_transactions", "verified_count", "corrected_count", "flagged_count", "total_revenue_npr", "total_expenses_npr", "net_profit_npr" }, "transactions": [...], "hud_state": "alert" | "idle", "tts_text": "..." }`).
- **`GET /api/finance/loan-readiness`**  
  Returns deterministic NPR financial metrics (`total_revenue`, `total_expenses`, `net_profit`, `profit_margin`, `inventory_asset_value`, `total_udharo_receivable`, `total_transactions`, `verified_or_corrected_transactions`, `flagged_transactions`, `unresolved_discrepancy_alerts`), `record_hygiene_score` (`0-100`), `tier` (`Bronze` | `Silver` | `Gold`), `eligible_credit_npr` (capped at `1,500,000`), `max_credit_cap_npr` (`1,500,000`), plain-English `factors`, concrete `improvement_actions` (with `estimated_credit_unlock_npr`), `hud_state`, and natural `tts_text`. Seed data starts in `Silver` tier (`72/100` Hygiene Score); uploading and confirming the corrected paper **Bill** visibly upgrades the factory to `Gold` tier (`100/100`).

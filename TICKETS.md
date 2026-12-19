/# AASTRA Stabilization & Smart Hybrid AI — Ticket Board

> Source Spec: [SPEC.md](./SPEC.md)  
> Status: `ready-for-agent`  
> Execution Mode: Work the **frontier** (any ticket whose blockers are all complete). Each ticket is a vertical tracer-bullet slice sized for one fresh agent context window and stored individually in `.scratch/aastra-stabilization/issues/`.

---

## Dependency Graph

```text
01 (Clean Slate & Minimal NPR Seed)
 ├──► 02 (Duplicate-Free Inventory & Inline Stock Editing)
 │     ├──► 04 (Gemini 2.5 Flash-Lite, Fallback, Grounded Matching & Paid-by-Default)
 │     │     ├──► 05 (Smart Hybrid Auto-Execute, 1-Click Undo, Price Recovery & Customer AASTRA) ──┐
 │     │     └──► 07 (Airtight Scan Paper Bill) ──────────────────────────────────────────────────┼──► 08 (Full E2E Verification)
 │     └──► 06 (COGS-Aware Accounting & Real-Time Dashboard KPIs) ────────────────────────────────┘
 └──► 03 (Unified SQLite Parties, Favourites & Interactive Customer Space)
       ├──► 04
       └──► 06
```

*(Note: Ticket 07 is blocked by 02, 04, and 06. Ticket 08 is blocked by 05, 06, and 07.)*

---

## Ticket Index

| # | Ticket | Blocked By | Status | File |
|---|---|---|---|---|
| 01 | **Clean Slate — Dead Code Removal, Stock Sheet & Commands Retirement, Minimal NPR Seed** | None (start immediately) | `done` | [01-clean-slate-and-minimal-npr-seed.md](./.scratch/aastra-stabilization/issues/01-clean-slate-and-minimal-npr-seed.md) |
| 02 | **Duplicate-Free Inventory & Full Inline Stock Editing** | 01 | `done` | [02-duplicate-free-inventory-and-inline-stock-editing.md](./.scratch/aastra-stabilization/issues/02-duplicate-free-inventory-and-inline-stock-editing.md) |
| 03 | **Unified SQLite Parties, Favourites & Interactive Customer Space** | 01 | `ready-for-agent` | [03-unified-sqlite-parties-and-customer-space.md](./.scratch/aastra-stabilization/issues/03-unified-sqlite-parties-and-customer-space.md) |
| 04 | **Gemini 2.5 Flash-Lite Provider, Fallback, Grounded Matching & Paid-by-Default** | 02, 03 | `ready-for-agent` | [04-gemini-provider-grounded-matching-and-paid-by-default.md](./.scratch/aastra-stabilization/issues/04-gemini-provider-grounded-matching-and-paid-by-default.md) |
| 05 | **Smart Hybrid Auto-Execute, 1-Click Undo, Price Recovery & Customer-Scoped AASTRA** | 04 | `ready-for-agent` | [05-smart-hybrid-auto-execute-undo-and-customer-aastra.md](./.scratch/aastra-stabilization/issues/05-smart-hybrid-auto-execute-undo-and-customer-aastra.md) |
| 06 | **COGS-Aware Shop-Owner Accounting & Real-Time Dashboard KPIs** | 02, 03 | `ready-for-agent` | [06-cogs-aware-accounting-and-realtime-kpis.md](./.scratch/aastra-stabilization/issues/06-cogs-aware-accounting-and-realtime-kpis.md) |
| 07 | **Airtight Scan Paper Bill — Server-Side Duplicate Guard, Unmatched Items & Clean Delete** | 02, 04, 06 | `ready-for-agent` | [07-airtight-scan-paper-bill.md](./.scratch/aastra-stabilization/issues/07-airtight-scan-paper-bill.md) |
| 08 | **Full Navigation, Filter, Real-Time Sync & Pitch End-to-End Verification** | 05, 06, 07 | `ready-for-agent` | [08-full-navigation-and-pitch-e2e-verification.md](./.scratch/aastra-stabilization/issues/08-full-navigation-and-pitch-e2e-verification.md) |

---

## Detailed Ticket Summaries

### 01 — Clean Slate — Dead Code Removal, Stock Sheet & Commands Retirement, Minimal NPR Seed
- **Blocked by:** None (can start immediately)
- **Deliverable:** Removes all orphaned legacy UI components, unused Firebase stack, legacy `₹` seed data, legacy root script, the **Commands** tab, and **Upload Stock Sheet** end-to-end (UI, Express proxy, FastAPI endpoint, service). Normalizes all currency displays to `Rs.` (NPR) and ships a clean, minimal, idempotent demo seed (5 properly priced **Inventory Items**, 4 parties with 2 Favourites, 5 clean **Transactions**) with 1-click **Reset Demo** inside a clean 6-tab workspace (**Ledger**, **Parties**, **Sales**, **Purchases**, **Stock**, **Profile**).

### 02 — Duplicate-Free Inventory & Full Inline Stock Editing
- **Blocked by:** 01
- **Deliverable:** Enforces strict case-insensitive uniqueness on **Inventory Item** name and SKU in SQLite (`409 Conflict` on duplicates, zero 2x/3x product clutter), adds full inline editing in the **Stock** view (name, unit, unit cost, selling price, quantity, category, reorder threshold), manages automatic low-stock **Alert** creation/resolution, and broadcasts live SSE refreshes across the workspace.

### 03 — Unified SQLite Parties, Favourites & Interactive Customer Space
- **Blocked by:** 01
- **Deliverable:** Consolidates all customers, retailers, and `is_favorite` flags inside SQLite (removing split-brain JSON party storage) so renames never break favourites or history. Upgrades clicking any party (especially from **Favourites**) into an interactive **Customer Space** with Total Bought, Total Paid, Balance Due, Order Count, searchable itemized history, inline **Log Sale**, **Record Payment**, **Toggle Favourite**, and **Edit Contact** actions, plus an **"Ask Aastra"** trigger.

### 04 — Gemini 2.5 Flash-Lite Provider, Fallback, Grounded Matching & Paid-by-Default
- **Blocked by:** 02, 03
- **Deliverable:** Fixes Cloud AI to **`gemini-2.5-flash-lite`** primary with automatic `429`/`503` fallback to **`gemini-2.5-flash`** (retaining OpenRouter `.env` compatibility). Upgrades natural-language matching to strip container noise (*"packets of"*, *"pieces of"*), fuzzy-match live SQLite **Inventory Items**, preserve true units (e.g., `Gallon` for Whole Milk), and convert dozens accurately (`15 dozens` → `180`). Enforces **Paid (Cash) by default** with zero automatic Udharo and clean opt-in **Credit / Balance Due** tracking only when explicitly requested, plus live negative-stock blocking.

### 05 — Smart Hybrid Auto-Execute, 1-Click Undo, Price Recovery & Customer-Scoped AASTRA
- **Blocked by:** 04
- **Deliverable:** Executes clear, unambiguous single commands immediately (`<50ms` via local engine) with a **1-click Undo** button backed by an atomic undo endpoint (`POST /api/actions/{id}/undo`) that reverses stock, ledger, and customer totals cleanly. Adds conversational price recovery (plus inline price support like `"at Rs. 25 each"`) so unknown or unpriced items never save `Rs. 0` sales. Connects **Customer Space**'s **"Ask Aastra"** button (`customer_id` context) so AASTRA answers buyer-specific questions and gives simple, grounded suggestions directly from live SQLite records.

### 06 — COGS-Aware Shop-Owner Accounting & Real-Time Dashboard KPIs
- **Blocked by:** 02, 03
- **Deliverable:** Captures item-level `cost_of_goods_sold` on every confirmed sale and cleanly separates **Net Sales**, **Net Cash Flow** (every real rupee in minus out), and **Estimated Profit** (`Net Sales - COGS - Operating Expenses`) alongside **Inventory Asset Value**, **Receivables (Balance Due)**, **Record Hygiene Score**, and **Loan-Readiness Report**—verified to update accurately to the exact rupee in real time via SSE on every action.

### 07 — Airtight Scan Paper Bill — Server-Side Duplicate Guard, Unmatched Items & Clean Delete
- **Blocked by:** 02, 04, 06
- **Deliverable:** Hardens **Scan Paper Bill** with **`gemini-2.5-flash-lite`** Vision OCR + deterministic Python math auditing, enforces **server-side duplicate bill rejection** (`409 Conflict`) on both upload and confirmation, allows toggling each unmatched line item between **Expense Only** and **Add to Stock** (with validated selling price > 0) in the 1-Click Preview & Approve card, and supports clean Ledger deletion of confirmed scanned **Bills** that reverses stock and cash/purchase impact atomically.

### 08 — Full Navigation, Filter, Real-Time Sync & Pitch End-to-End Verification
- **Blocked by:** 05, 06, 07
- **Deliverable:** Verifies every public route (`#/` → `#/login`), all 6 workspace tabs, every search bar, filter pill, modal, SSE update, **Customer Space**, **Smart Hybrid + Undo**, **Scan Paper Bill**, and **Reset Demo** against the live Express + FastAPI stack, fixing any remaining edge cases while preserving the updated website's visual design and leaving Voice untouched.

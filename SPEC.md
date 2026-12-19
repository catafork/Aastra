# AASTRA End-to-End Platform Stabilization, Smart Hybrid AI & Customer Space Specification

> Status: `ready-for-agent`

## Problem Statement

Small business and inventory factory owners using the updated AASTRA website face critical reliability and trust breakdowns that make the product unusable in real operations and unacceptable in a live investor pitch:

- **Broken natural-language sales & hallucinated replies**: Telling AASTRA *"Nitin bought 15 dozens of biscuits"* or *"Nitin bought 5 Whole Milk Gallon"* either repeatedly adds the same item instead of recording a sale, breaks when container phrasing like *"packets of biscuits"* is used, fabricates wrong units (`packet` for `Whole Milk Gallon`), records `Rs. 0` sales, or silently forces normal cash purchases onto unpaid credit (**Udharo**).
- **Frozen dashboards & stale numbers**: Sales, stock quantities, revenue, cash flow, and profit metrics fail to update cleanly in real time when transactions occur; buying inventory distorts profit because accounting treats cash outflow as a loss instead of tracking true cost of goods sold.
- **Duplicate items & fragile inventory updates**: Adding new **Inventory Items** throws unpredictable results or allows the same product to appear two or three times, while **Inventory Items** created via chat default to `Rs. 0` selling price and immediately break subsequent sales.
- **Unreliable document flows**: Duplicate **Bills** can be confirmed multiple times without server-side rejection, unmatched line items cannot be added to inventory cleanly, scanned **Bills** cannot be deleted from the ledger, and the half-broken **Stock Sheet** upload flow creates confusion and overwrites live stock counts.
- **Disconnected Parties & Favourites**: Customer and retailer **Favourites** live in a separate JSON file outside the primary SQLite database, causing silent desyncs, and clicking a regular customer only opens a thin read-only popup instead of an interactive **Customer Space** where the owner can inspect full purchase/debt history, take action, and ask AASTRA directly about that buyer.
- **Broken AI model config & cluttered repo**: The backend points to an invalid Gemini model identifier (`gemini-3.5-flash-lite`), dead/orphaned frontend components and unused Firebase layers pollute the repository, legacy `₹` currency strings mix with NPR (`Rs.`), the demo database is polluted with test junk, and an unnecessary **Commands** tab clutters navigation.

## Solution

**AASTRA** is stabilized into a clean, pitch-ready, local-first AI operations platform for small businesses and inventory factories operating in **NPR (`Rs.`)**, backed by a single unified SQLite database and a fast **Smart Hybrid** AI architecture powered by **`gemini-2.5-flash-lite`** (with automatic fallback to **`gemini-2.5-flash`** and drop-in OpenRouter `.env` compatibility).

- **Instant Smart Hybrid Execution with 1-Click Undo**: Clear, unambiguous single chat commands (where the **Inventory Item** exists, selling price > 0, and stock is sufficient) execute immediately in under 50ms via the deterministic local engine—updating Stock, Sales, Parties, Cash Flow, Profit, and the Dashboard in real time—with a **1-click Undo** button on the reply. Risky or ambiguous operations (**Scan Paper Bill**, missing-price items, or brand-new products) use a **1-Click Preview & Approve** gate.
- **Grounded Matching & Paid-by-Default**: AASTRA strips container noise (*"packets of"*, *"pieces of"*), fuzzy-matches real SQLite **Inventory Items**, preserves each item's true unit, converts dozens accurately, and defaults every sale to **Paid (Cash)**—removing automatic Udharo completely and tracking **Credit / Balance Due** only when explicitly requested. If an item is missing or unpriced, AASTRA pauses and asks for the price right in chat instead of guessing or saving `Rs. 0`.
- **Unified SQLite Customer Space**: All customers, retailers, and **Favourites** live in SQLite. Clicking any party opens a dedicated, interactive **Customer Space** showing total bought, total paid, balance due, order count, itemized history, inline actions (**Log Sale**, **Record Payment**, **Toggle Favourite**, **Edit Contact**), and an **"Ask Aastra"** shortcut scoped directly to that buyer's live ledger.
- **Airtight Paper Bill Scanning & Real Shop-Owner Accounting**: **Stock Sheet** upload and the **Commands** tab are removed cleanly. **Scan Paper Bill** enforces server-side duplicate blocking, supports adding unmatched items to inventory or logging them as expenses, and supports clean deletion. Every single rupee updates **Net Sales**, **Net Cash Flow** (every rupee in minus every rupee out), and **Estimated Profit** (COGS-aware) in real time via SSE.
- **Lean Codebase & Minimal Resettable Dataset**: Dead/orphaned UI files, unused Firebase code, and stray `₹` strings are removed while preserving the updated website's visual design. A crisp, minimal 5-item / 4-party demo dataset with 1-click **Reset Demo** ensures clean, repeatable testing and demos.

## User Stories

### Natural-Language Sales, Smart Hybrid Execution & Undo

1. As a business owner, I want to tell AASTRA *"Nitin bought 15 dozens of biscuits"* and have it match the real `Biscuits` **Inventory Item**, convert `15 dozens` into `180` countable units, calculate the exact NPR total, deduct stock, log the **Transaction**, and update Nitin's **Customer Space** immediately, so that I see the whole workspace update in real time during daily work or a live pitch.
2. As a business owner, I want clear, unambiguous single chat commands (sale, stock adjustment, payment) to auto-execute immediately with a **1-click Undo** button in the chat reply, so that routine operations feel instantaneous without losing safety.
3. As a business owner, I want clicking **Undo** on an auto-executed action to atomically reverse the **Transaction**, restore the deducted **Inventory Item** quantity, and revert the customer's totals and balance, so that mistakes leave zero trace in my books.
4. As a business owner, I want AASTRA to understand natural phrasing like *"packets of biscuits"*, *"pieces of dairy milk"*, or *"5 Whole Milk Gallon"* by stripping container noise and fuzzy-matching against real SQLite **Inventory Items**, so that phrasing variations never trigger false "out of stock" errors or random replies.
5. As a business owner, I want AASTRA to always preserve each **Inventory Item**'s real unit (such as `Gallon`, `packet`, `kg`, or `piece`), so that it never fabricates `"packet"` when I sell `"Whole Milk Gallon"`.
6. As a business owner, I want every sale to default to **Paid (Cash)** with zero automatic Udharo and no mention of "Udharo" in default replies, so that normal cash sales never accidentally show up as customer debt.
7. As a business owner, I want AASTRA to record a sale as **Credit / Balance Due** (or partial payment) only when I explicitly say *"on credit"*, *"unpaid"*, *"debt"*, or specify a partial paid amount, so that credit tracking stays clean and intentional.
8. As a business owner, I want AASTRA to block any sale if the requested quantity exceeds live stock in SQLite, so that my inventory never silently goes negative.
9. As a business owner, I want AASTRA to never save a `Rs. 0` sale or guess a random price when an **Inventory Item** has no selling price or does not exist in inventory yet, so that my financial records stay trustworthy.
10. As a business owner, I want AASTRA to pause when I try to sell an unknown or unpriced item and ask me clearly in chat for the selling price (e.g., *"Mango Juice isn't in Stock yet — reply with the price like 'Rs. 120 per box' and I'll add it and record Nitin's sale"*), so that I can finish the sale smoothly in one reply.
11. As a business owner, I want to include an inline price directly in a chat sale or stock-add command (e.g., *"Add 20 packets of Biscuits at Rs. 25 each"*), so that new items are immediately sellable with valid pricing.

### Inventory Management & Duplicate Prevention

12. As a business owner, I want strict case-insensitive uniqueness on **Inventory Item** names and SKUs enforced at the database layer, so that the same product can never appear twice or three times in my Stock list.
13. As a business owner, I want adding a new **Inventory Item** via the Stock UI or via chat to validate inputs cleanly and never break the app or produce random results, so that growing my catalog is effortless.
14. As a business owner, I want to edit any **Inventory Item**'s name, unit, unit cost, selling price, quantity, category, and reorder threshold cleanly from the Stock view, so that I can keep catalog details accurate without deleting and re-adding items.
15. As a business owner, I want automatic low-stock **Alerts** to appear whenever an **Inventory Item** drops to or below its reorder threshold and automatically resolve once restocked, so that I always know what needs reordering.

### Real-Time Updates & Shop-Owner Accounting

16. As a business owner, I want every single rupee entering or leaving my business—whether from chat, a manual form, **Customer Space**, **Undo**, delete, or **Scan Paper Bill**—to immediately update the Dashboard, Ledger, Sales, Purchases, Stock, and Parties views in real time via SSE, so that I never see stale numbers.
17. As a business owner, I want my Dashboard and Ledger KPIs to clearly show **Net Sales** (total invoiced sales minus sales returns), so that I know my true top-line revenue.
18. As a business owner, I want my Dashboard and Ledger KPIs to clearly show **Net Cash Flow** (every real rupee received from cash sales, credit payments, and other income minus every real rupee paid out for purchases, expenses, and refunds), so that my cash position reflects reality down to the last rupee.
19. As a business owner, I want my Dashboard and Ledger KPIs to clearly show **Estimated Profit** calculated using real **Inventory Item** unit cost (Sales Revenue minus Cost of Goods Sold minus Operating Expenses), so that buying stock to sell later does not falsely make my business look unprofitable.
20. As a business owner, I want my Dashboard to reflect live **Inventory Value** and **Receivables (Balance Due)** alongside my **Loan-Readiness Report** and **Record Hygiene Score**, so that I have a complete financial picture in one place.
21. As a business owner, I want every monetary value across the entire website—including public pages, workspace tables, KPI cards, chat replies, and modals—to display consistently in **`Rs.` (NPR)** with zero stray `₹` symbols, so that the platform looks polished and cohesive.

### Unified Parties, Favourites & Interactive Customer Space

22. As a business owner, I want all customers, retailers, and **Favourites** stored in the single SQLite database (with no separate JSON party file), so that starring, renaming, or updating a party never falls out of sync.
23. As a business owner, I want to filter my **Parties** view by `All`, `Favourites`, `Customers`, and `Retailers` and star/unstar regular buyers with one click, so that my top regular customers are always one click away.
24. As a business owner, I want clicking any customer or retailer (especially from **Favourites**) to open their dedicated **Customer Space**, so that I can see everything about them in one clean view.
25. As a business owner, I want each **Customer Space** to display their summary metrics (Total Bought, Total Paid, Outstanding Balance Due, Order Count) and their complete searchable itemized history (what they bought, exact quantity & unit, price, date, payment status), so that I have full visibility into our relationship.
26. As a business owner, I want inline quick actions inside the **Customer Space** to **Log Sale**, **Record Payment**, **Toggle Favourite**, and **Edit Contact**, so that I can manage a regular customer without leaving their space.
27. As a business owner, I want an **"Ask Aastra"** button inside each **Customer Space** that scopes AASTRA directly to that customer's exact SQLite ledger and history, so that AASTRA answers questions like *"What does Ramesh usually buy?"* or *"How much does Sita owe?"* fast, accurately, and in simple language.

### Fast AI Reasoning, Suggestions & Free-Tier Reliability

28. As a business owner, I want AASTRA to run on **`gemini-2.5-flash-lite`** via Google AI Studio (with automatic fallback to **`gemini-2.5-flash`** on rate limits and `.env` support for OpenRouter), so that cloud reasoning and bill OCR actually work reliably on the free tier.
29. As a business owner, I want common operational commands (sales, stock checks, payments, customer balance lookups) handled locally in under 50ms without spending AI quota, so that AASTRA stays lightning-fast and never hits free-tier rate limits during a pitch.
30. As a business owner, I want AASTRA's **Business Pulse** suggestions and free-form Q&A to read live SQLite data and respond in short, plain, actionable sentences, so that any shop owner can understand and act on advice immediately.

### Airtight Scan Paper Bill & Removal of Stock Sheet

31. As a business owner, I want **Upload Stock Sheet** removed completely from the workspace and backend, so that there are no confusing or half-working bulk CSV buttons cluttering the UI.
32. As a business owner, I want to upload a photo of a paper supplier **Bill** via **Scan Paper Bill**, have Vision OCR extract vendor, date, bill number, line items, subtotal, tax, and printed total, and have deterministic Python math audit every line and total before showing a **1-Click Preview & Approve** card.
33. As a business owner, I want duplicate paper **Bills** (matching vendor + bill number, or vendor + date + total) to be blocked strictly on the server during confirmation as well as in the UI, so that the same bill can never be recorded two or four times.
34. As a business owner, I want unmatched line items from a scanned **Bill** to give me a clear choice to either **add them to Stock** or **log them as Expense-only**, so that legitimate new purchases aren't silently lost and junk SKUs aren't created by accident.
35. As a business owner, I want to be able to delete a confirmed scanned **Bill** cleanly from the Ledger (reversing its expense/purchase impact cleanly), so that I am never stuck with an undeletable entry.

### Navigation, Clean Dataset & Codebase Hygiene

36. As a business owner, I want the **Commands** tab removed so the workspace has exactly 6 clean navigation tabs (**Ledger**, **Parties**, **Sales**, **Purchases**, **Stock**, **Profile**) alongside the AASTRA Live Strip and AASTRA Chat Rail, so that navigation is focused and clutter-free.
37. As a business owner, I want every navigation link, filter pill, search bar, modal, and action button across both the public site and the 6 workspace tabs to work reliably without dead clicks or broken routes, while keeping the updated website's visual design intact.
38. As a presenter and tester, I want a small, super-clean demo dataset (**5 Inventory Items** with realistic cost/selling prices and units, **4 Parties** with **2 Favourites**, and **5 clean Transactions**) and a working **1-click Reset Demo** button, so that I can test and pitch repeatedly from a spotless starting state.
39. As an engineer maintaining the project, I want all dead/orphaned frontend components, unused Firebase files, legacy `₹` seed files, and legacy root scripts removed, so that the repository has one clean, unambiguous code path.

## Implementation Decisions

### AI Provider, Fallback & Smart Hybrid Execution
- **Model Configuration**: Update backend configuration defaults and `.env` template to use `gemini-2.5-flash-lite` as primary (`LLM_MODEL` and `VISION_MODEL`) and add an optional `LLM_FALLBACK_MODEL` defaulting to `gemini-2.5-flash`. Keep the single OpenAI-compatible client so OpenRouter remains a 2-line `.env` switch. On HTTP `429` or `503` from the primary model, the AI client retries once against the fallback model before degrading gracefully.
- **Smart Hybrid Execution Policy**:
  - **Auto-Execute + Undo**: When the local deterministic router (or grounded tool call) resolves a single unambiguous write (`log_sale`, `record_payment`, `update_stock`) where the target **Inventory Item** exists, `selling_price > 0`, quantity is valid, and stock is sufficient, the backend commits the SQLite transaction immediately, records an executed action entry with reversible metadata, refreshes **Alerts**, and returns `auto_executed: true` plus `undo_action_id` and updated workspace state.
  - **1-Click Undo Endpoint**: Add a backend undo endpoint (`POST /api/actions/{id}/undo`) exposed through the Express bridge. Calling it inside a single `BEGIN IMMEDIATE` SQLite transaction verifies the action is confirmed and not already undone, reverses stock deltas, removes/reverses the linked **Transaction** and customer ledger entry, recalculates customer totals/balance, refreshes **Alerts**, marks the action `undone`, and broadcasts an SSE refresh.
  - **Preview & Approve Gate**: **Scan Paper Bill**, missing-price/unknown-item creation, and ambiguous actions continue to stage a **Pending Action** (`status = 'pending'`) requiring 1-click **Approve & Save** or **Cancel**.
- **Natural-Language Matching & Conversational Price Recovery**:
  - Upgrade the deterministic command parser and inventory matcher to strip container/filler words (`packet(s) of`, `piece(s) of`, `box(es) of`, `bottle(s) of`, `pack(s) of`, `unit(s) of`), normalize plurals, perform token/fuzzy matching against real SQLite **Inventory Items**, and preserve the matched item's true `unit` (never overriding `Gallon` with `packet`).
  - Support inline pricing in chat (`at Rs. 25 each`, `@ 120`, `for Rs. 500`).
  - When a sale references an unknown **Inventory Item** or one with `selling_price <= 0`, store a lightweight pending clarification context in the chat session (no `Rs. 0` **Transaction** created) and prompt the owner concisely for the selling price; if the owner replies with a price in the next turn, resolve the item price and proceed cleanly.
- **Paid-by-Default Policy**: Default `payment_status` to `paid` across both the local command router and the AI system prompt/tool schema. Only set `credit` (internally mapped cleanly alongside existing ledger fields) or `partial` when the user explicitly specifies credit/unpaid/debt or a partial amount paid. Replace "Udharo" in default user-facing replies with plain terms (`Paid`, `Credit / Balance Due`).

### Unified SQLite Schema (Parties, Favourites & Accounting)
- **Unify Parties & Favourites in SQLite**: Extend the SQLite `customers` table with `party_type` (`customer` | `retailer`, default `customer`), `is_favorite` (`INTEGER DEFAULT 0`), and `email` (`TEXT DEFAULT ''`), with safe additive migration on startup for existing DBs. Remove party/favourite persistence from the Express JSON store so SQLite is the single source of truth for all customers, retailers, and favourites.
- **Customer Space API & Aastra Context**:
  - Enhance the customer detail endpoint (`GET /api/customers/{id}`) to return full summary totals (`total_bought`, `total_paid`, `balance_due`, `order_count`, `is_favorite`, `party_type`, contact info) plus complete itemized transaction/ledger history.
  - Allow `POST /api/chat` to accept an optional `customer_id` context field so clicking **"Ask Aastra"** inside a **Customer Space** injects that exact customer's SQLite ledger and purchase history directly into AASTRA's context for fast, grounded answers and suggestions.
- **COGS-Aware Accounting**:
  - Store or compute `cost_of_goods_sold` on confirmed sales using the matched **Inventory Item**'s `unit_cost * quantity` at sale time (stored in `items_json` / transaction metadata with safe fallback to current `unit_cost`).
  - Finance summary & dashboard totals expose three distinct, unambiguous metrics in integer paisa math:
    - **Net Sales** = `Sales - Sales Returns`
    - **Net Cash Flow** = `(Cash Sales + Credit Payments Received + Other Income) - (Purchases Paid + Expenses Paid + Cash Refunds)`
    - **Estimated Profit** = `Net Sales - COGS - Operating Expenses`
  - Keep **Inventory Asset Value**, **Receivables (Balance Due)**, **Record Hygiene Score**, and **Loan-Readiness Report** computed deterministically from SQLite.

### Scan Paper Bill Hardening & Stock Sheet Removal
- **Remove Stock Sheet**: Remove the Stock Sheet upload service, FastAPI `/api/inventory/upload-sheet` route, Express proxy route, `bulk_update_stock` action handling, frontend upload buttons/handlers, and sample CSV file.
- **Harden Scan Paper Bill**:
  - Enforce server-side duplicate rejection inside **both** bill staging and `confirm_pending_action` (checking vendor + bill number, or vendor + bill date + total inside `BEGIN IMMEDIATE`) so a duplicate **Bill** can never be committed more than once.
  - Extend the **Scan Paper Bill** preview payload and confirmation handler so each unmatched line item can be toggled by the user to either **Add to Stock** (creating a clean **Inventory Item** with unit cost & editable selling price) or **Expense Only**.
  - Allow deleting confirmed **Bill** transactions via the standard Ledger delete endpoint, reversing associated purchase/expense totals and stock increments cleanly inside a single SQLite transaction.

### Clean Minimal Seed Dataset & Currency Normalization
- Replace the 10-item / 10-transaction seed with a minimal, realistic Nepal business dataset in NPR (`Rs.`):
  - **5 Inventory Items** (e.g., `Biscuits` in `packet`, `Whole Milk` in `Gallon`, `Wai Wai Noodles` in `packet`, `Frooti Pack` in `pack`, `Cooking Oil` in `liter`) — every item with valid `unit_cost > 0`, `selling_price > 0`, realistic stock, and reorder threshold.
  - **4 Parties** (e.g., `Nitin Sharma` [Customer, Favourite], `Ramesh Traders` [Retailer, Favourite], `Sita Kirana Store` [Customer], `Himalayan Mart` [Retailer]).
  - **5 clean Transactions** covering paid sales, a purchase, an expense, and one small explicit credit balance so **Net Sales**, **Net Cash Flow**, **Estimated Profit**, **Customer Space**, and **Loan-Readiness** all look crisp and realistic on first load.
- Normalize all remaining `₹` symbols across public pages and frontend utilities to `Rs.` (NPR).

### Frontend Workspace Polish & Dead Code Removal
- **Remove Commands Tab**: Reduce workspace tabs to 6: **Ledger**, **Parties**, **Sales**, **Purchases**, **Stock**, **Profile**. Remove the Commands tab component and all Upload Stock Sheet triggers.
- **Upgrade `PartySpace` into Interactive Customer Space**: Convert the read-only party dialog into a rich interactive drawer/modal with summary cards, searchable itemized history, inline **Log Sale**, **Record Payment**, **Toggle Favourite**, **Edit Contact**, and an **"Ask Aastra"** button that focuses the AASTRA Chat Rail scoped to that customer.
- **Inline Stock Editing & Chat Undo**: Add inline edit capability for **Inventory Items** (name, unit, cost, selling price, quantity, reorder threshold) and render a **1-click Undo** button on auto-executed AASTRA replies.
- **Real-Time Sync**: Ensure every Express mutating route and proxy call emits the SSE refresh event (`data: refresh`), and ensure the workspace immediately refreshes KPIs, tables, alerts, and open **Customer Space** data on every SSE event or local mutation.
- **Delete Dead Code**: Remove orphaned legacy UI components in `src/components/`, unused Firebase client/store/rules/config files, legacy `₹` seed data, and the legacy root Python script, while keeping the updated website's visual design and layout intact and leaving the Voice mic untouched.

## Testing Decisions

- **What makes a good test**: Tests verify external behavior and real business outcomes through public boundaries—never asserting on private helper functions or internal implementation details. Every backend test runs against a fresh, isolated temporary SQLite database.
- **Primary Seam — FastAPI Application Boundary (Existing)**: In-process HTTP test client exercising the full backend end-to-end:
  - Minimal clean seed and idempotent **Reset Demo** (5 items, 4 parties, 2 favourites, 5 transactions).
  - Natural-language sales (`"Nitin bought 15 dozens of biscuits"`, `"packets of biscuits"`, `"5 Whole Milk Gallon"`): unit preservation, dozen conversion, Paid-by-default (zero automatic credit), **Smart Hybrid** immediate execution, and **1-click Undo** reversal.
  - Explicit credit sale (`"on credit"`) and partial payment updating **Customer Space** balance due.
  - Unknown or unpriced **Inventory Item** pausing in chat without creating a `Rs. 0` **Transaction**, then completing when the owner supplies a price.
  - Case-insensitive duplicate **Inventory Item** rejection (`409 Conflict`) and full inline edit updates.
  - Unified SQLite **Parties / Favourites / Customer Space** CRUD, favourite toggle persistence across renames, and customer-scoped AASTRA chat queries.
  - **Scan Paper Bill** math audit, **server-side duplicate bill rejection** on confirm, unmatched item add-to-stock vs expense-only toggle, and clean bill deletion.
  - COGS-aware accounting (**Net Sales**, **Net Cash Flow**, **Estimated Profit**) verified to the exact rupee after sales, purchases, expenses, payments, and undos.
  - Confirmation that retired **Stock Sheet** endpoints are removed.
- **External Boundary Seam — Pluggable AI / Vision Client (Existing)**: Automated tests run with `LLM_PROVIDER=mock` so the suite is fast, deterministic, and offline-safe, while also verifying fallback behavior when a primary model returns `429`/`503`.
- **Full-Stack & UI Seam — Frontend Tests, Production Build & Live Express Verification (Existing)**:
  - Frontend unit tests for accounting totals and `Rs.` formatting.
  - TypeScript & Vite production build verifying zero broken imports after dead-code and Stock Sheet/Commands removal.
  - End-to-end verification against the live Express + FastAPI server confirming SSE real-time updates and every navigation route, filter pill, modal, and action across the public site and all 6 workspace tabs.
- **Prior Art**: Follows the existing test fixture conventions in the repository's backend pytest suite (isolated temp SQLite DB + FastAPI test client + `LLM_PROVIDER=mock`) and frontend Vitest accounting tests.

## Out of Scope

- Voice recognition, microphone handling, or TTS changes (explicitly deferred for a later phase; existing mic UI is left untouched).
- **Upload Stock Sheet** (`.csv`/`.xlsx`) import functionality (explicitly retired in favor of **Scan Paper Bill**).
- The **Commands** catalog tab (explicitly removed to simplify workspace navigation).
- Redesigning the overall website aesthetic or public marketing layout (visual design stays intact; only targeted UI polish for **Customer Space**, **Scan Paper Bill** preview, inline Stock edit, and Chat Undo).
- Live outbound WhatsApp Business API or SMTP email delivery (local Outbox persistence only).
- Pushing commits to remote git branches.

## Further Notes

- All monetary values are strictly in **NPR (`Rs.`)** using integer paisa arithmetic on the frontend and rounded 2-decimal precision on the backend so every penny is accounted for without floating-point drift.
- Work stays on the `backend.nitin` branch on top of the current working tree, auditing every file cleanly with zero git conflicts.
- Do not push to the remote repository until the full implementation and end-to-end verification pass cleanly.

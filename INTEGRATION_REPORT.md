# AASTRA workspace verification · 20 December 2026

The updated pages from upstream main at `adb9693` run from the existing project root. Keep the Express server and Python backend on the same revision. The React entry point is `src/App.tsx` and the dashboard is `src/pages/WorkspacePage.tsx`.

## Run locally

Use `uv sync` in `backend` and `npm ci --legacy-peer-deps` at the project root for a fresh installation. Put the Google AI Studio configuration in `backend/.env`. Run `npm run dev` at the root and open [the local website](http://localhost:3000). Express starts FastAPI on loopback if it is absent. Restart any previously running backend first. Keep the FastAPI port private. Only the Express bridge authenticates website users.

## Repeat the sales check

Use a fresh test account. The [three-row sheet](examples/stock-check.csv) contains absolute stock counts. Reimporting it replaces matching counts after approval. Do not use this fixture on a live account.

1. Upload the CSV, review the valid and skipped rows, then approve. Biscuits start at 200 pieces and sell for Rs. 3.25 each.
2. Type “Nitin bought 15 dozens of biscuits” and approve once. Expect 20 left, a single Rs. 585 sale and Rs. 585 cash in.
3. Type “Nitin bought 3 biscuits paid 2.50” and approve. Expect 17 left and Rs. 7.25 open Udharo.
4. Type “Nitin paid 1.01” and approve. In Parties, star Nitin, open Favorites and select Nitin. Expect Rs. 594.75 purchased, Rs. 588.51 paid and Rs. 6.24 outstanding.
5. Ask “What did Nitin buy?” and “Cash flow”. Try “Nitin bought 1 tea” to check ambiguity. Tea Green has no sale price. Set it in Stock before selling.
6. To repeat from zero, use a fresh test business or the separate demo. Reset Demo replaces the demo account's records and preferences.

## What was checked

- 54 FastAPI tests with temporary SQLite files, 13 TypeScript tests, Ruff, mypy, TypeScript compilation and the production build.
- Chromium on the updated five public routes and seven workspace tabs. The browser scenario covered login, demo reset, duplicate CSV rows, approval, paid and partial sales, collection, a favorite's history, reload, simulated bill upload, manual itemized sale, stock sync in a second tab, a 390-pixel dashboard, sign-out and an empty registration.
- Live Google AI Studio vision read a synthetic bill with 5 biscuits at Rs. 2.15 and Rs. 10.75 total. Real supplier photos and free-tier availability will vary. Check the preview before approval.

Run the automated checks from the repository root.

```bash
(cd backend && uv run pytest && uv run ruff check aastra tests && uv run mypy aastra tests)
node --import tsx src/utils/aastraEngine.test.ts
npm run lint
npm run build
```

## Data and limits

- The original SQLite file remains the legacy demo. Each non-demo business has a separate SQLite file under the configured database's adjacent `.workspaces` directory. Account data and contact preferences remain in the JSON store. No historical rows were deleted, deduplicated or assigned to individual businesses. Review any earlier shared or browser-only records before migration.
- Chat drafts require confirmation. Unspecified payment defaults to paid. A later collection adds cash without recording new sales. The manual ledger lets the owner explicitly select a stock item or enter a financial entry alone.
- Only matched bill lines restock inventory. Unmatched lines remain in the purchase total. Scanned bills cannot be deleted with the ordinary transaction delete button. Review corrections separately.
- The existing finance report estimates profit from recorded revenue and outgoings. It does not implement cost-of-goods-sold accounting or factory production costing. This check did not include deployment, browser-specific voice behavior or production load testing.

---


# Archived integration report · 19 December 2026

The following section describes the prior build. Its setup instructions, fallback behavior and gap list have been superseded.

> Last updated: 2026-12-19 | Branch: `backend.nitin`

## 1. Current Status

All 7 backend tickets (`TICKETS.md`) are complete and verified (`42/42` automated backend tests passing, 0 warnings, strict type-check and lint clean). The React + Express website from `main` has been merged into `backend.nitin` and wired directly to the local Python AASTRA backend.

## 2. How to Run Locally

Start both servers in two terminals:

1. **AASTRA Python Backend** (port `8000`):
   ```bash
   cd backend
   uv run uvicorn aastra.main:app --host 127.0.0.1 --port 8000
   ```
2. **Website + Express Bridge** (port `3000`):
   ```bash
   npm install --legacy-peer-deps
   npm run dev
   ```
3. Open **http://localhost:3000** in your browser and sign in with the pre-seeded demo account:
   - **Username**: `demo`
   - **Password**: `aastra123`

## 3. What Was Connected

- **Express Bridge & Reverse Proxy (`server.ts`)**:
  - Proxies requests from the website to the local Python AASTRA backend (including file uploads for paper Bills and Stock Sheets).
  - Loads live factory Inventory Items, confirmed Transactions, Customer Spaces (with live Udharo balances), Alerts, Business Pulse suggestions, and the NPR Loan-Readiness Report directly from SQLite.
  - Falls back cleanly to the local JSON store if the Python backend is stopped.
- **Typed Frontend Client (`src/lib/apiClient.ts`)**:
  - Added typed client functions for AASTRA Brain chat, 1-click Pending Action confirm/cancel, Paper Bill scanning, and Demo Reset.
- **Workspace UI (`src/components/WorkspacePage.tsx`)**:
  - Routed typed and spoken commands in the right-hand AASTRA Voice rail through the live AASTRA Brain with spoken audio playback.
  - Added the **1-Click Confirmation Gate** approval card (`Approve & Save` / `Cancel`) that refreshes the workspace immediately after confirmation.
  - Added the **AASTRA Live** intelligence bar showing the live Loan-Readiness tier (`Silver` / `Gold`), Record Hygiene Score, Eligible Credit in NPR, active Alerts, open Udharo, **Scan Paper Bill**, and **Reset Demo**.

## 4. Live End-to-End Test Results (9 / 9 Passed)

| Check | Result | Observed Output |
|---|---|---|
| Website Home Page | **PASS** | Loads cleanly on port 3000 |
| Demo Account Login | **PASS** | Signed in as `Himalayan Factory Operations` |
| Demo Reset via Website | **PASS** | Cleanly resets SQLite demo state |
| Live Workspace Sync | **PASS** | 10 Inventory Items, 10 Transactions, **Silver** tier (72/100 Hygiene Score) |
| Live Stock Question | **PASS** | *"You currently have 48 packs of Frooti Mango Pack in stock (selling price Rs. 120)."* |
| Ramesh Udharo Sale + 1-Click Confirm | **PASS** | Frooti stock updated `48 -> 36`; total Udharo rose to `Rs. 14,040` |
| Automatic Ramesh Udharo Reminder | **PASS** | *"Reminder: Ramesh has an unpaid Udharo balance of 1,440 rupees (including 12 x Frooti Mango Pack)."* |
| Paper Bill Scan + Confirm (Silver -> Gold) | **PASS** | Upgraded to **Gold** tier (`100/100` Hygiene Score, `Rs. 45,336` eligible credit) |
| Demo Reset Restore | **PASS** | Restored cleanly back to **Silver** tier (`72/100`) |

## 5. Known Gaps / Next Work Items to Improve

- **Manual CRUD & Stock Edits**: Currently manual "Add Entry", "Delete Entry", and manual stock edits still write to the Express JSON store rather than the Python SQLite backend — only AASTRA Voice/Chat, Paper Bill Scan, and Demo Reset write to SQLite.
- **Dedicated UI Views for Backend Features**:
  - Dedicated **Business Pulse** suggestion cards panel (currently fetched in state, not yet rendered as clickable cards).
  - Dedicated **Alerts** drawer/tab showing low-stock, bill discrepancy, and overdue Udharo alerts.
  - Dedicated **Messy Stock Sheet** (`.csv` / `.xlsx`) uploader UI.
  - Dedicated **Nepal Supplier Catalog** price comparison view and **Messages Outbox** view.
  - Detailed **Customer Space** drawer showing itemized purchase & payment history per customer (e.g., Ramesh).
  - Detailed **Loan-Readiness Report** modal/tab showing all 5 factor breakdowns and clickable improvement actions.
- **Currency Formatting Consistency**: Existing website UI components still show `₹` in several places instead of Nepal `Rs.` / NPR.
- **Local AI / Cloud API Key Switching**: Currently defaults to `mock` mode; connecting a live Cloud API key or local AI server via `backend/.env` will enable open-ended natural language beyond mock patterns.

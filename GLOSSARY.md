# AASTRA

AASTRA is a local-first AI operations platform for a Nepal-based inventory factory (operating in NPR), unifying live stock tracking, customer credit (**Udharo**) management, bill and stock-sheet auditing, supplier research, communications, and loan-readiness reporting under human-in-the-loop approval.

## Language

### Core Navigation

**Space**:
One of four top-level operational views organizing the factory's data for instant navigation and search: Inventory, Customers, Suppliers, and Finance.
_Avoid_: Module, tab, section

**Customer Space**:
An individual buyer's searchable sub-space inside the Customers **Space**, holding their purchases, payment history, and current **Udharo** balance.
_Avoid_: Client profile, buyer ledger, customer folder

### Inventory & Credit

**Inventory Item**:
A tracked stock product or raw material owned by the factory, with a category, current quantity, reorder threshold, unit cost, and selling price in NPR.
_Avoid_: Product, SKU record, stock row

**Udharo**:
An unpaid credit balance owed by a customer who took **Inventory Items** without paying in full, tracked inside their **Customer Space** and settled via payments.
_Avoid_: Debt, IOU, unpaid tab, credit balance

**Transaction**:
A confirmed financial ledger entry representing a customer sale (`paid`, `udharo`, or `partial`), a customer payment, a supplier purchase, or a business expense in NPR.
_Avoid_: Record, log, payment

### Documents & Safety

**Bill**:
A paper supplier purchase or expense document scanned into AASTRA, audited for math errors, duplicates, and unmatched physical items before being recorded as a **Transaction**.
_Avoid_: Invoice, receipt, voucher

**Stock Sheet**:
An uploaded spreadsheet (`.csv` or `.xlsx`) containing potentially messy inventory rows that AASTRA cleans, audits for errors, and stages as a bulk **Pending Action** (`UPDATE` for existing **Inventory Items**, `NEW_ITEM` for new ones).
_Avoid_: Messy spreadsheet, Excel dump, bulk file

**Pending Action**:
A single staged state-changing operation (updating stock, bulk stock import, logging a sale or **Udharo**, recording a payment, recording a **Bill**, or sending a message) awaiting explicit 1-click user confirmation or cancellation.
_Avoid_: Draft action, queued job, proposal

### Intelligence & Finance

**Business Pulse**:
A deterministic snapshot computed from live factory data—low-stock **Inventory Items**, highest/oldest **Udharo** balances, top movers, and unresolved **Alerts**—used to power fast, data-backed suggestions.
_Avoid_: Analytics cache, AI summary

**Supplier Catalog**:
A local reference directory of Nepal-based suppliers, item prices in NPR, and lead details used to compare reorder options deterministically without relying on live web search.
_Avoid_: Web lookup, vendor cache

**Alert**:
A system-generated notification flagging an operational issue such as low stock on an **Inventory Item**, overdue **Udharo**, or a discrepancy found in a **Bill** or **Stock Sheet**.
_Avoid_: Warning, notification, flag

**Loan-Readiness Report**:
A deterministic financial and collateral-free credit eligibility summary computed from confirmed **Transactions**, **Inventory Item** asset value, outstanding **Udharo**, and the **Record Hygiene Score**, including actionable upgrade tips.
_Avoid_: Credit check, bank form

**Record Hygiene Score**:
A 0–100 audit quality score measuring the share of verified or corrected **Transactions** penalized by unresolved discrepancy **Alerts**, used to determine the factory's loan tier (`Bronze`, `Silver`, `Gold`).
_Avoid_: Audit rating, trust score

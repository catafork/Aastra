"""Pydantic v2 response schemas and shared domain types for AASTRA."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

HudState = Literal["idle", "thinking", "awaiting_confirmation", "success", "alert"]
LlmProvider = Literal["mock", "cloud", "local"]
AlertSeverity = Literal["info", "warning", "critical"]
AlertType = Literal["low_stock", "bill_discrepancy", "udharo_overdue", "cashflow"]
ErrorCode = Literal[
    "http_error",
    "validation_error",
    "conflict_error",
    "internal_server_error",
]


class SpokenResponse(BaseModel):
    """Shared base for responses carrying a HUD state and spoken summary."""

    hud_state: HudState
    tts_text: str


class HealthResponse(SpokenResponse):
    """System readiness status for the database and active AI provider."""

    status: Literal["ok", "degraded"]
    database: Literal["connected", "error"]
    llm_provider: LlmProvider
    llm_model: str
    vision_model: str


class SeededCounts(BaseModel):
    """Counts of records populated during demo reset."""

    inventory_items: int
    customers: int
    transactions: int
    alerts: int


class DemoResetResponse(SpokenResponse):
    """Result of wiping and re-seeding the factory demo database."""

    status: Literal["ok"]
    message: str
    seeded_counts: SeededCounts
    starting_tier: Literal["Bronze", "Silver", "Gold"] = "Gold"


class InventoryItemResponse(BaseModel):
    """Single Inventory Item with computed low-stock status."""

    id: int
    sku: str
    name: str
    category: str
    quantity: float
    unit: str
    reorder_threshold: float
    unit_cost: float
    selling_price: float
    supplier_name: str
    supplier_contact: str
    is_low_stock: bool
    stock_value_npr: float
    updated_at: str


class InventoryCategoryGroup(BaseModel):
    """Category bucket inside the Inventory Space."""

    category: str
    item_count: int
    low_stock_count: int
    items: list[InventoryItemResponse]


class InventorySummary(BaseModel):
    """Aggregate summary counts for the Inventory Space."""

    total_items: int
    total_categories: int
    low_stock_count: int
    total_inventory_value_npr: float


class InventorySpaceResponse(SpokenResponse):
    """Full Inventory Space response grouped by category."""

    summary: InventorySummary
    categories: list[InventoryCategoryGroup]


class InventoryCreateRequest(BaseModel):
    """Manual creation payload for a new Inventory Item."""

    name: str = Field(..., min_length=1, max_length=120)
    sku: str = ""
    category: str = "General"
    quantity: float = Field(default=0.0, ge=0.0)
    unit: str = "units"
    reorder_threshold: float = Field(default=5.0, ge=0.0)
    unit_cost: float | None = Field(default=None, ge=0.0)
    selling_price: float = Field(default=0.0, ge=0.0)
    supplier_name: str = "Local Supplier"
    supplier_contact: str = ""

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Item name must be at least 2 characters.")
        return cleaned

    @field_validator("sku")
    @classmethod
    def _validate_create_sku(cls, value: str) -> str:
        if not value or not value.strip():
            return ""
        cleaned = value.strip().upper().replace(" ", "-")
        alnum = "".join(ch for ch in cleaned if ch.isalnum() or ch in ("_", "-"))
        if len(alnum) < 2 or len(alnum) > 32 or alnum != cleaned:
            raise ValueError("SKU must be 2 to 32 letters, numbers, dashes, or underscores.")
        return alnum


class InventoryUpdateRequest(BaseModel):
    """Manual update payload for an existing Inventory Item."""

    name: str | None = Field(default=None, max_length=120)
    sku: str | None = None
    category: str | None = None
    expected_quantity: float | None = None
    quantity: float | None = Field(default=None, ge=0.0)
    unit: str | None = None
    reorder_threshold: float | None = Field(default=None, ge=0.0)
    unit_cost: float | None = Field(default=None, ge=0.0)
    selling_price: float | None = Field(default=None, ge=0.0)
    supplier_name: str | None = None
    supplier_contact: str | None = None

    @field_validator("name")
    @classmethod
    def _validate_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Item name must be at least 2 characters.")
        return cleaned

    @field_validator("sku")
    @classmethod
    def _validate_optional_sku(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper().replace(" ", "-")
        alnum = "".join(ch for ch in cleaned if ch.isalnum() or ch in ("_", "-"))
        if len(alnum) < 2 or len(alnum) > 32 or alnum != cleaned:
            raise ValueError("SKU must be 2 to 32 letters, numbers, dashes, or underscores.")
        return alnum

    @field_validator("unit", "category")
    @classmethod
    def _validate_non_blank_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class CustomerCreateRequest(BaseModel):
    """Manual creation or upsert payload for a Customer Space."""

    name: str = Field(..., min_length=2, max_length=120)
    phone: str = ""
    email: str = ""
    address: str = ""
    notes: str = ""
    party_type: Literal["customer", "retailer"] = "customer"
    is_favorite: bool = False


class CustomerUpdateRequest(BaseModel):
    """Manual update payload for a Customer Space."""

    name: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    notes: str | None = None
    party_type: Literal["customer", "retailer"] | None = None
    is_favorite: bool | None = None


class CustomerPaymentRequest(BaseModel):
    """Inline payment payload recorded directly inside a Customer Space."""

    amount: float = Field(..., gt=0.0)
    notes: str = ""


class TransactionCreateRequest(BaseModel):
    """Manual Finance / Ledger entry creation payload."""

    inventory_id: int | None = None
    quantity: float = Field(default=1, gt=0)
    type: TransactionType
    vendor_or_customer: str = "Walk-in Customer"
    description: str = Field(..., min_length=2, max_length=200)
    amount: float = Field(..., gt=0.0)
    payment_status: PaymentStatus = "paid"
    paid_amount: float | None = Field(default=None, ge=0.0)
    bill_date: str | None = None
    category_label: str | None = None
    source: str = "Manual"


class AlertResponse(BaseModel):
    """Single active operational Alert."""

    id: int
    severity: AlertSeverity
    alert_type: AlertType
    message: str
    is_resolved: bool
    created_at: str


class AlertsSummary(BaseModel):
    """Counts of active Alerts by severity and type."""

    total_active: int
    critical_count: int
    warning_count: int
    info_count: int
    by_type: dict[AlertType, int] = Field(default_factory=dict)


class AlertsResponse(SpokenResponse):
    """Active Alerts view."""

    summary: AlertsSummary
    alerts: list[AlertResponse]


class ErrorResponse(SpokenResponse):
    """Structured error response guaranteed never to expose raw tracebacks."""

    error: ErrorCode
    detail: str
    status_code: int
    hud_state: HudState = "alert"


LedgerEntryType = Literal["sale_paid", "sale_udharo", "sale_partial", "payment"]
TransactionType = Literal["sale", "purchase", "expense", "customer_payment"]
PaymentStatus = Literal["paid", "udharo", "partial"]
AuditStatus = Literal["verified", "flagged", "corrected"]


class LineItem(BaseModel):
    """Itemized Inventory Item line recorded on a sale, purchase, or ledger entry."""

    name: str
    unit: str = ""
    quantity: float
    unit_price: float
    unit_cost: float = 0.0
    total: float


class CustomerSummaryResponse(BaseModel):
    """Summary of a single Customer Space."""

    id: int
    name: str
    phone: str
    email: str = ""
    address: str
    udharo_balance: float
    total_purchases: float
    total_paid: float
    order_count: int = 0
    has_udharo: bool
    notes: str
    party_type: Literal["customer", "retailer"] = "customer"
    is_favorite: bool = False
    created_at: str
    updated_at: str


class CustomersSpaceSummary(BaseModel):
    """Factory-wide aggregate totals for the Customers Space."""

    total_customers: int
    customers_with_udharo: int
    total_udharo_receivable_npr: float
    total_purchases_npr: float
    total_paid_npr: float


class CustomersSpaceResponse(SpokenResponse):
    """All Customer Spaces with overall factory Udharo receivable."""

    summary: CustomersSpaceSummary
    customers: list[CustomerSummaryResponse]


class CustomerLedgerEntryResponse(BaseModel):
    """Single purchase or payment record inside a Customer Space."""

    id: int
    customer_id: int
    transaction_id: int | None
    entry_type: LedgerEntryType
    items: list[LineItem]
    total_amount: float
    paid_amount: float
    udharo_delta: float
    balance_after: float
    notes: str
    created_at: str


class CustomerDetailResponse(SpokenResponse):
    """Individual Customer Space with purchase history, payment history, and balance due."""

    customer: CustomerSummaryResponse
    total_bought: float = 0.0
    total_paid: float = 0.0
    balance_due: float = 0.0
    order_count: int = 0
    purchase_history: list[CustomerLedgerEntryResponse]
    payment_history: list[CustomerLedgerEntryResponse]
    ledger: list[CustomerLedgerEntryResponse]


class SupplierSearchHit(BaseModel):
    """Supplier match aggregated from Inventory Items."""

    supplier_name: str
    supplier_contact: str
    item_count: int
    items: list[str]
    categories: list[str]


class FinanceSearchHit(BaseModel):
    """Transaction match inside the Finance Space."""

    id: int
    type: TransactionType
    vendor_or_customer: str
    payment_status: PaymentStatus
    total_amount: float
    bill_number: str | None
    bill_date: str | None
    audit_status: AuditStatus
    created_at: str


class SearchSpacesResult(BaseModel):
    """Categorized matches across all four factory Spaces."""

    inventory: list[InventoryItemResponse]
    customers: list[CustomerSummaryResponse]
    suppliers: list[SupplierSearchHit]
    finance: list[FinanceSearchHit]


class UnifiedSearchResponse(SpokenResponse):
    """Unified global search result grouped across all four Spaces."""

    query: str
    total_matches: int
    spaces: SearchSpacesResult


PendingActionType = Literal[
    "update_stock",
    "log_sale",
    "record_payment",
    "send_message",
    "record_bill",
]
PendingActionStatus = Literal["pending", "confirmed", "cancelled", "undone"]
MessageChannel = Literal["whatsapp", "email", "local"]
MessageStatus = Literal["drafted", "sent", "failed"]


class PendingActionResponse(BaseModel):
    """Single staged Pending Action waiting for 1-click user confirmation."""

    id: int
    action_type: PendingActionType
    summary_text: str
    diff_preview: dict[str, Any]
    status: PendingActionStatus
    created_at: str
    resolved_at: str | None = None


class CustomerReminderResponse(BaseModel):
    """Automatic unpaid Udharo reminder surfaced when a customer is mentioned."""

    customer_id: int
    customer_name: str
    udharo_balance: float
    recent_unpaid_items: list[str]
    reminder_text: str


class ChatRequest(BaseModel):
    """Incoming natural-language message for the AASTRA Brain."""

    message: str = Field(..., min_length=1)
    session_id: str = "default"
    customer_id: int | None = None

    @field_validator("message")
    @classmethod
    def _reject_blank_message(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message cannot be empty or whitespace.")
        return stripped


class VoiceRequest(BaseModel):
    """Incoming voice transcript forwarded to the AASTRA Brain pipeline."""

    transcript: str = Field(..., min_length=1)
    session_id: str = "default"

    @field_validator("transcript")
    @classmethod
    def _reject_blank_transcript(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Transcript cannot be empty or whitespace.")
        return stripped


AnalystPriority = Literal["critical", "high", "medium", "opportunity"]
AnalystCategory = Literal[
    "restock",
    "udharo",
    "cashflow",
    "margin",
    "growth",
    "hygiene",
    "supplier",
    "inventory",
]
AnalystTone = Literal["neutral", "positive", "warning", "danger"]
AnalystBriefKind = Literal[
    "business_pulse",
    "inventory_summary",
    "product_summary",
    "financial_summary",
    "loan_readiness",
    "supplier_research",
    "alerts_summary",
]


class AnalystMetric(BaseModel):
    """Single KPI tile rendered inside a structured AASTRA analyst brief."""

    label: str
    value: str
    subtext: str | None = None
    tone: AnalystTone = "neutral"


class AnalystInsight(BaseModel):
    """Prioritized, impact-quantified analyst recommendation with a 1-click follow-up."""

    priority: AnalystPriority
    category: AnalystCategory
    title: str
    detail: str
    impact_label: str
    recommendation: str
    suggested_prompt: str


class AnalystBrief(BaseModel):
    """Structured executive briefing returned alongside analytical AASTRA chat replies."""

    kind: AnalystBriefKind
    title: str
    headline: str
    metrics: list[AnalystMetric] = Field(default_factory=list)
    insights: list[AnalystInsight] = Field(default_factory=list)


class ChatResponse(SpokenResponse):
    """AASTRA Brain reply with optional Pending Action, Undo handle, Customer reminder, and Analyst Brief."""

    reply: str
    session_id: str
    pending_action: PendingActionResponse | None = None
    auto_executed: bool = False
    undo_action_id: int | None = None
    dashboard_state: DashboardStateSnapshot | None = None
    customer_reminder: CustomerReminderResponse | None = None
    analysis: AnalystBrief | None = None


class UnmatchedBillItemDecision(BaseModel):
    """Owner's choice for an unmatched line item in a scanned paper bill."""

    name: str = Field(..., min_length=1)
    action: Literal["expense_only", "add_to_stock"] = "expense_only"
    selling_price: float | None = None
    unit: str | None = None
    category: str | None = None
    reorder_threshold: float | None = None


class ConfirmActionRequest(BaseModel):
    """Optional confirmation payload (e.g. unmatched paper bill item choices & bill mode)."""

    unmatched_decisions: list[UnmatchedBillItemDecision] = Field(default_factory=list)
    bill_mode: Literal["purchase", "sale"] | None = None


class DashboardStateSnapshot(BaseModel):
    """Fresh dashboard snapshot returned immediately after confirming a Pending Action."""

    inventory_summary: InventorySummary
    customers_summary: CustomersSpaceSummary
    alerts_summary: AlertsSummary
    active_alerts: list[AlertResponse]


class ActionResolutionResponse(SpokenResponse):
    """Result of confirming, cancelling, or undoing a Pending Action."""

    status: Literal["confirmed", "cancelled", "undone"]
    action: PendingActionResponse
    dashboard_state: DashboardStateSnapshot | None = None


class MessageResponse(BaseModel):
    """Single message record in the AASTRA Messages Outbox."""

    id: int
    channel: MessageChannel
    recipient_name: str
    recipient_contact: str
    subject: str
    body: str
    status: MessageStatus
    created_at: str
    sent_at: str | None = None


class MessagesOutboxSummary(BaseModel):
    """Aggregate counts for the Messages Outbox."""

    total_messages: int
    sent_count: int
    drafted_count: int
    by_channel: dict[MessageChannel, int] = Field(default_factory=dict)


class MessagesOutboxResponse(SpokenResponse):
    """Messages Outbox listing drafted and sent WhatsApp, Email, and local messages."""

    summary: MessagesOutboxSummary
    messages: list[MessageResponse]


BillAuditIssueType = Literal[
    "missing_field",
    "invalid_value",
    "line_math_error",
    "subtotal_mismatch",
    "total_mismatch",
    "duplicate_bill",
    "resolves_flagged_bill",
]
DuplicateMatchType = Literal["vendor_and_bill_number", "vendor_date_and_total"]


class ExtractedBillLineItem(BaseModel):
    """Raw line item extracted by Stage 1 Vision model before deterministic audit."""

    name: str = ""
    quantity: float = 0.0
    unit_price: float = 0.0
    printed_line_total: float | None = None


class ExtractedBillData(BaseModel):
    """Raw structured bill fields extracted by Stage 1 Vision model."""

    vendor_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    bill_type: Literal["purchase", "sale"] = "purchase"
    line_items: list[ExtractedBillLineItem] = Field(default_factory=list)
    printed_subtotal: float | None = None
    tax: float = 0.0
    printed_total: float | None = None


class AuditedBillLineItem(BaseModel):
    """Line item after deterministic Python math verification."""

    line_number: int
    name: str
    quantity: float
    unit_price: float
    printed_line_total: float | None = None
    computed_total: float
    has_math_error: bool
    math_difference: float = 0.0


class BillAuditIssue(BaseModel):
    """Single human-readable audit finding on a paper Bill."""

    issue_type: BillAuditIssueType
    severity: AlertSeverity
    message: str


class BillAuditReport(BaseModel):
    """Deterministic Python math, missing-field, and duplicate audit report."""

    has_errors: bool
    missing_fields: list[str]
    audited_line_items: list[AuditedBillLineItem]
    computed_subtotal: float
    printed_subtotal: float | None = None
    tax: float
    computed_total: float
    printed_total: float | None = None
    total_difference: float
    is_duplicate: bool
    duplicate_match_type: DuplicateMatchType | None = None
    duplicate_transaction_id: int | None = None
    resolves_flagged_transaction_id: int | None = None
    issues: list[BillAuditIssue]


class SmartSplitMatchedItem(BaseModel):
    """Matched Inventory Item previewing exact before/after stock increments."""

    inventory_id: int
    sku: str
    inventory_name: str
    bill_item_name: str
    quantity_to_add: float
    unit: str
    quantity_before: float
    quantity_after: float
    unit_price: float
    computed_total: float


class SmartSplitUnmatchedItem(BaseModel):
    """Physical item on the Bill not found in Inventory Items (never auto-created)."""

    name: str
    quantity: float
    unit_price: float
    computed_total: float
    reason: str


class SmartSplitPreview(BaseModel):
    """Smart Split breakdown separating matched Inventory Items from unmatched physical items."""

    matched_items: list[SmartSplitMatchedItem]
    unmatched_items: list[SmartSplitUnmatchedItem]


class BillUploadResponse(SpokenResponse):
    """Full 2-stage Paper Bill upload, deterministic audit, Smart Split, and Pending Action."""

    filename: str
    extracted: ExtractedBillData
    audit: BillAuditReport
    smart_split: SmartSplitPreview
    pending_action: PendingActionResponse


SuggestionPriority = Literal["high", "medium", "low"]
SuggestionCategory = Literal[
    "bill_discrepancy",
    "low_stock",
    "udharo_collection",
    "top_mover",
]


class BusinessPulseSuggestion(BaseModel):
    """Single prioritized, data-backed Business Pulse action card."""

    id: str
    category: SuggestionCategory
    priority: SuggestionPriority
    title: str
    description: str
    recommended_action: str
    suggested_prompt: str
    metrics: dict[str, Any] = Field(default_factory=dict)


class BusinessPulseSummary(BaseModel):
    """Live factory operational counts backing the Business Pulse."""

    total_suggestions: int
    high_priority_count: int
    medium_priority_count: int
    low_priority_count: int
    low_stock_items_count: int
    unresolved_discrepancies_count: int
    open_udharo_customers_count: int
    total_udharo_receivable_npr: float


class BusinessPulseResponse(SpokenResponse):
    """Prioritized Business Pulse suggestions computed directly from SQLite."""

    generated_at: str
    summary: BusinessPulseSummary
    suggestions: list[BusinessPulseSuggestion]


class MatchedInventorySummary(BaseModel):
    """Live Inventory Item matched during a Supplier Catalog price lookup."""

    id: int
    sku: str
    name: str
    category: str
    quantity: float
    reorder_threshold: float
    unit: str
    unit_cost: float
    selling_price: float
    supplier_name: str
    is_low_stock: bool


class SupplierQuoteOption(BaseModel):
    """Single local Nepal supplier quote from the deterministic Supplier Catalog."""

    supplier_name: str
    city: str
    contact: str
    unit_price_npr: float
    min_order_qty: float
    lead_time_days: int
    estimated_total_npr: float
    savings_vs_current_npr: float | None = None
    notes: str
    is_current_supplier: bool = False


class SupplierResearchResponse(SpokenResponse):
    """Deterministic local Nepal Supplier Catalog comparison and reorder estimate."""

    query: str
    matched_inventory_item: MatchedInventorySummary | None = None
    recommended_reorder_quantity: float
    unit: str
    current_unit_cost_npr: float | None = None
    suppliers: list[SupplierQuoteOption]
    best_option: SupplierQuoteOption
    estimated_best_total_npr: float
    potential_savings_npr: float
    recommended_action: str
    research_log_id: int


class TransactionItemResponse(BaseModel):
    """Single confirmed Transaction inside the Finance Space."""

    id: int
    type: TransactionType
    vendor_or_customer: str
    customer_id: int | None = None
    payment_status: PaymentStatus
    paid_amount: float
    udharo_amount: float
    items: list[LineItem]
    subtotal: float
    tax: float
    total_amount: float
    cost_of_goods_sold: float = 0.0
    bill_number: str | None = None
    bill_date: str | None = None
    audit_status: AuditStatus
    audit_notes: str
    created_at: str


class TransactionsSummary(BaseModel):
    """Aggregate NPR financial totals and audit counts for confirmed Transactions."""

    total_transactions: int
    verified_count: int
    corrected_count: int
    flagged_count: int
    total_revenue_npr: float
    total_expenses_npr: float
    net_profit_npr: float
    net_sales_npr: float = 0.0
    net_cash_flow_npr: float = 0.0
    estimated_profit_npr: float = 0.0
    cost_of_goods_sold_npr: float = 0.0
    operating_expenses_npr: float = 0.0
    inventory_asset_value_npr: float = 0.0
    receivables_npr: float = 0.0


class TransactionsSpaceResponse(SpokenResponse):
    """Finance Space transactions listing with aggregate totals."""

    summary: TransactionsSummary
    transactions: list[TransactionItemResponse]


LoanTier = Literal["Bronze", "Silver", "Gold"]
FactorImpact = Literal["positive", "neutral", "negative"]


class LoanFactorBreakdown(BaseModel):
    """Plain-English explanation of one factor in the Loan-Readiness Report."""

    key: str
    label: str
    value_display: str
    impact: FactorImpact
    explanation: str


class LoanImprovementAction(BaseModel):
    """Concrete action showing how to improve the Record Hygiene Score or credit eligibility."""

    id: str
    priority: SuggestionPriority
    title: str
    description: str
    estimated_credit_unlock_npr: int
    suggested_prompt: str


class LoanReadinessResponse(SpokenResponse):
    """Deterministic NPR Loan-Readiness Report with tier, credit estimate, and upgrade actions."""

    total_revenue: float
    total_expenses: float
    net_profit: float
    profit_margin: float
    net_sales: float = 0.0
    net_cash_flow: float = 0.0
    estimated_profit: float = 0.0
    cost_of_goods_sold: float = 0.0
    operating_expenses: float = 0.0
    inventory_asset_value: float
    total_udharo_receivable: float
    total_transactions: int
    verified_or_corrected_transactions: int
    flagged_transactions: int
    unresolved_discrepancy_alerts: int
    record_hygiene_score: int
    tier: LoanTier
    eligible_credit_npr: int
    max_credit_cap_npr: int
    factors: list[LoanFactorBreakdown]
    improvement_actions: list[LoanImprovementAction]

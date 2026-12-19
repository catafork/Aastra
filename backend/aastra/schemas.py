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
    starting_tier: Literal["Silver"] = "Silver"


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
    quantity: float
    unit_price: float
    total: float


class CustomerSummaryResponse(BaseModel):
    """Summary of a single Customer Space."""

    id: int
    name: str
    phone: str
    address: str
    udharo_balance: float
    total_purchases: float
    total_paid: float
    has_udharo: bool
    notes: str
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
    """Individual Customer Space with purchase history, payment history, and Udharo balance."""

    customer: CustomerSummaryResponse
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
    "bulk_update_stock",
    "log_sale",
    "record_payment",
    "send_message",
    "record_bill",
]
PendingActionStatus = Literal["pending", "confirmed", "cancelled"]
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


class ChatResponse(SpokenResponse):
    """AASTRA Brain reply with optional single Pending Action and Customer reminder."""

    reply: str
    session_id: str
    pending_action: PendingActionResponse | None = None
    customer_reminder: CustomerReminderResponse | None = None


class DashboardStateSnapshot(BaseModel):
    """Fresh dashboard snapshot returned immediately after confirming a Pending Action."""

    inventory_summary: InventorySummary
    customers_summary: CustomersSpaceSummary
    alerts_summary: AlertsSummary
    active_alerts: list[AlertResponse]


class ActionResolutionResponse(SpokenResponse):
    """Result of confirming or cancelling a Pending Action."""

    status: Literal["confirmed", "cancelled"]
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

"""FastAPI application entry point for the AASTRA backend."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from aastra.config import Settings
from aastra.db import check_database_health
from aastra.formatting import sanitize_tts
from aastra.schemas import (
    ActionResolutionResponse,
    AlertsResponse,
    AuditStatus,
    BillUploadResponse,
    BusinessPulseResponse,
    ChatRequest,
    ChatResponse,
    CustomerDetailResponse,
    CustomersSpaceResponse,
    DemoResetResponse,
    ErrorCode,
    ErrorResponse,
    HealthResponse,
    InventorySpaceResponse,
    LoanReadinessResponse,
    MessagesOutboxResponse,
    SeededCounts,
    StockSheetUploadResponse,
    SupplierResearchResponse,
    TransactionsSpaceResponse,
    TransactionType,
    UnifiedSearchResponse,
    VoiceRequest,
)
from aastra.seed import ensure_seeded_database, reset_and_seed_database
from aastra.services.actions import cancel_pending_action, confirm_pending_action
from aastra.services.alerts import get_active_alerts
from aastra.services.bills import process_bill_upload
from aastra.services.brain import handle_chat_turn
from aastra.services.customers import get_customer_detail, get_customers_space
from aastra.services.finance import get_loan_readiness_report, get_transactions_space
from aastra.services.inventory import get_inventory_space
from aastra.services.messages import get_messages_outbox
from aastra.services.search import search_all_spaces
from aastra.services.stock_sheets import process_stock_sheet_upload
from aastra.services.suggestions import get_business_pulse
from aastra.services.suppliers import research_nepal_suppliers


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the AASTRA FastAPI application."""
    runtime_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        ensure_seeded_database(runtime_settings.resolved_db_path)
        yield

    app = FastAPI(
        title="AASTRA Backend API",
        description=(
            "Local-first, voice-output-ready AI operations backend for a Nepal-based "
            "inventory factory operating in NPR."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = runtime_settings

    # Permissive CORS for local frontend development across localhost ports.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(StarletteHTTPException)
    async def handle_starlette_http_exception(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = str(exc.detail) if exc.detail else "The requested resource could not be found."
        error_code: ErrorCode = "conflict_error" if exc.status_code == 409 else "http_error"
        payload = ErrorResponse(
            error=error_code,
            detail=detail,
            status_code=exc.status_code,
            hud_state="alert",
            tts_text=sanitize_tts(f"Sorry, that request could not be completed. {detail}"),
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_exception(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        error_count = len(exc.errors())
        detail = f"Invalid request input ({error_count} validation issue{'s' if error_count != 1 else ''})."
        payload = ErrorResponse(
            error="validation_error",
            detail=detail,
            status_code=422,
            hud_state="alert",
            tts_text="Some of the input details look invalid. Please check and try again.",
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(_request: Request, _exc: Exception) -> JSONResponse:
        payload = ErrorResponse(
            error="internal_server_error",
            detail="An unexpected server error occurred. Please try again.",
            status_code=500,
            hud_state="alert",
            tts_text="Something went wrong on the server. Please try again in a moment.",
        )
        return JSONResponse(
            status_code=500,
            content=payload.model_dump(),
            headers={"Access-Control-Allow-Origin": "*"},
        )

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    def health_check() -> HealthResponse:
        """Report SQLite readiness and active AI provider/model configuration."""
        db_ok = check_database_health(runtime_settings.resolved_db_path)
        if db_ok:
            return HealthResponse(
                status="ok",
                database="connected",
                llm_provider=runtime_settings.llm_provider,
                llm_model=runtime_settings.llm_model,
                vision_model=runtime_settings.vision_model,
                hud_state="idle",
                tts_text=(
                    f"AASTRA is ready. The local database is connected and using the "
                    f"{runtime_settings.llm_provider} AI provider."
                ),
            )
        return HealthResponse(
            status="degraded",
            database="error",
            llm_provider=runtime_settings.llm_provider,
            llm_model=runtime_settings.llm_model,
            vision_model=runtime_settings.vision_model,
            hud_state="alert",
            tts_text="AASTRA could not reach the local database. Please check the server.",
        )

    @app.post("/api/demo/reset", response_model=DemoResetResponse, tags=["System"])
    def demo_reset() -> DemoResetResponse:
        """Wipe and re-seed deterministic Nepal factory demo data in NPR."""
        counts = reset_and_seed_database(runtime_settings.resolved_db_path)
        return DemoResetResponse(
            status="ok",
            message="Factory demo database reset to realistic Nepal starting state (Silver tier).",
            seeded_counts=SeededCounts(**counts),
            starting_tier="Silver",
            hud_state="success",
            tts_text=(
                f"Demo factory data has been reset with {counts['inventory_items']} inventory "
                f"items, {counts['customers']} customers, and {counts['alerts']} active alerts."
            ),
        )

    @app.get("/api/inventory", response_model=InventorySpaceResponse, tags=["Inventory Space"])
    def inventory_space() -> InventorySpaceResponse:
        """Return all Inventory Items grouped by category with low-stock flags."""
        return get_inventory_space(runtime_settings.resolved_db_path)

    @app.get("/api/alerts", response_model=AlertsResponse, tags=["Alerts"])
    def active_alerts() -> AlertsResponse:
        """Return active unresolved low-stock, bill discrepancy, and Udharo alerts."""
        return get_active_alerts(runtime_settings.resolved_db_path)

    @app.get("/api/customers", response_model=CustomersSpaceResponse, tags=["Customers Space"])
    def customers_space() -> CustomersSpaceResponse:
        """Return all Customer Spaces with Udharo balances and overall receivable total."""
        return get_customers_space(runtime_settings.resolved_db_path)

    @app.get(
        "/api/customers/{customer_id}",
        response_model=CustomerDetailResponse,
        tags=["Customers Space"],
    )
    def customer_detail(customer_id: int) -> CustomerDetailResponse:
        """Return one Customer Space with itemized purchase and payment history."""
        return get_customer_detail(runtime_settings.resolved_db_path, customer_id)

    @app.get("/api/search", response_model=UnifiedSearchResponse, tags=["Search"])
    def unified_search(q: str = "") -> UnifiedSearchResponse:
        """Search across Inventory, Customers, Suppliers, and Finance Spaces."""
        return search_all_spaces(runtime_settings.resolved_db_path, q)

    @app.post("/api/chat", response_model=ChatResponse, tags=["AASTRA Brain"])
    def chat_with_aastra(body: ChatRequest) -> ChatResponse:
        """Ask AASTRA a question or stage a single Pending Action for 1-click approval."""
        return handle_chat_turn(
            runtime_settings.resolved_db_path,
            runtime_settings,
            message=body.message,
            session_id=body.session_id,
        )

    @app.post("/api/voice", response_model=ChatResponse, tags=["AASTRA Brain"])
    def voice_transcript_with_aastra(body: VoiceRequest) -> ChatResponse:
        """Thin voice-transcript wrapper running the exact same AASTRA Brain pipeline."""
        return handle_chat_turn(
            runtime_settings.resolved_db_path,
            runtime_settings,
            message=body.transcript,
            session_id=body.session_id,
        )

    @app.post(
        "/api/actions/{action_id}/confirm",
        response_model=ActionResolutionResponse,
        tags=["Confirmation Gate"],
    )
    def confirm_action(action_id: int) -> ActionResolutionResponse:
        """Execute a staged Pending Action atomically in 1 click and return fresh state."""
        return confirm_pending_action(runtime_settings.resolved_db_path, action_id)

    @app.post(
        "/api/actions/{action_id}/cancel",
        response_model=ActionResolutionResponse,
        tags=["Confirmation Gate"],
    )
    def cancel_action(action_id: int) -> ActionResolutionResponse:
        """Cancel a staged Pending Action cleanly without mutating any factory data."""
        return cancel_pending_action(runtime_settings.resolved_db_path, action_id)

    @app.get("/api/messages", response_model=MessagesOutboxResponse, tags=["Messages Outbox"])
    def messages_outbox() -> MessagesOutboxResponse:
        """Return drafted and sent WhatsApp, Email, and local messages."""
        return get_messages_outbox(runtime_settings.resolved_db_path)

    @app.post("/api/bills/upload", response_model=BillUploadResponse, tags=["Suppliers Space"])
    async def upload_paper_bill(
        file: Annotated[UploadFile, File(...)],
    ) -> BillUploadResponse:
        """Scan a paper supplier Bill, audit math & duplicates, apply Smart Split, and stage approval."""
        file_bytes = await file.read()
        return process_bill_upload(
            runtime_settings.resolved_db_path,
            runtime_settings,
            file_bytes=file_bytes,
            filename=file.filename or "bill.png",
            content_type=file.content_type or "",
        )

    @app.post(
        "/api/inventory/upload-sheet",
        response_model=StockSheetUploadResponse,
        tags=["Inventory Space"],
    )
    async def upload_stock_sheet(
        file: Annotated[UploadFile, File(...)],
    ) -> StockSheetUploadResponse:
        """Clean and audit a messy .csv or .xlsx Stock Sheet and stage a bulk Pending Action."""
        file_bytes = await file.read()
        return process_stock_sheet_upload(
            runtime_settings.resolved_db_path,
            file_bytes=file_bytes,
            filename=file.filename or "stock_sheet.csv",
        )

    @app.get(
        "/api/suggestions",
        response_model=BusinessPulseResponse,
        tags=["Business Pulse"],
    )
    def business_pulse_suggestions() -> BusinessPulseResponse:
        """Return prioritized, data-backed Business Pulse action cards from live SQLite data."""
        return get_business_pulse(runtime_settings.resolved_db_path)

    @app.get(
        "/api/suppliers/research",
        response_model=SupplierResearchResponse,
        tags=["Suppliers Space"],
    )
    def supplier_price_research(
        item: Annotated[str, Query(..., min_length=1, description="Inventory item name or SKU to compare")],
    ) -> SupplierResearchResponse:
        """Compare local Nepal Supplier Catalog prices, estimate reorder cost, and log research."""
        if not item.strip():
            raise RequestValidationError(
                [
                    {
                        "type": "string_too_short",
                        "loc": ("query", "item"),
                        "msg": "Item query cannot be blank.",
                        "input": item,
                    }
                ]
            )
        return research_nepal_suppliers(runtime_settings.resolved_db_path, item)

    @app.get(
        "/api/transactions",
        response_model=TransactionsSpaceResponse,
        tags=["Finance Space"],
    )
    def finance_transactions(
        tx_type: TransactionType | None = None,
        audit_status: AuditStatus | None = None,
    ) -> TransactionsSpaceResponse:
        """Return confirmed Finance Space transactions with NPR totals and audit status."""
        return get_transactions_space(
            runtime_settings.resolved_db_path,
            tx_type=tx_type,
            audit_status=audit_status,
        )

    @app.get(
        "/api/finance/loan-readiness",
        response_model=LoanReadinessResponse,
        tags=["Finance Space"],
    )
    def finance_loan_readiness() -> LoanReadinessResponse:
        """Compute the deterministic NPR Loan-Readiness Report, tier, and credit estimate."""
        return get_loan_readiness_report(runtime_settings.resolved_db_path)

    return app


app = create_app()

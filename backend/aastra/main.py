"""FastAPI application entry point for the AASTRA backend."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from aastra.config import Settings
from aastra.db import check_database_health, db_session, init_schema
from aastra.formatting import sanitize_tts
from aastra.schemas import (
    ActionResolutionResponse,
    AlertsResponse,
    AuditStatus,
    BillUploadResponse,
    BusinessPulseResponse,
    ChatRequest,
    ChatResponse,
    ConfirmActionRequest,
    CustomerCreateRequest,
    CustomerDetailResponse,
    CustomerPaymentRequest,
    CustomersSpaceResponse,
    CustomerSummaryResponse,
    CustomerUpdateRequest,
    DemoResetResponse,
    ErrorCode,
    ErrorResponse,
    HealthResponse,
    InventoryCreateRequest,
    InventoryItemResponse,
    InventorySpaceResponse,
    InventoryUpdateRequest,
    LoanReadinessResponse,
    MessagesOutboxResponse,
    SeededCounts,
    SupplierResearchResponse,
    TransactionCreateRequest,
    TransactionItemResponse,
    TransactionsSpaceResponse,
    TransactionType,
    UnifiedSearchResponse,
    VoiceRequest,
)
from aastra.seed import ensure_seeded_database, reset_and_seed_database
from aastra.services.actions import (
    cancel_pending_action,
    confirm_pending_action,
    undo_confirmed_action,
)
from aastra.services.alerts import get_active_alerts
from aastra.services.bills import process_bill_upload
from aastra.services.brain import handle_chat_turn
from aastra.services.customers import (
    create_or_update_customer,
    delete_customer,
    get_customer_detail,
    get_customers_space,
    record_customer_payment,
    update_customer,
)
from aastra.services.finance import (
    create_manual_transaction,
    delete_transaction,
    get_loan_readiness_report,
    get_transactions_space,
)
from aastra.services.inventory import (
    create_inventory_item,
    delete_inventory_item,
    get_inventory_space,
    update_inventory_item,
)
from aastra.services.messages import get_messages_outbox
from aastra.services.search import search_all_spaces
from aastra.services.suggestions import get_business_pulse
from aastra.services.suppliers import research_nepal_suppliers


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the AASTRA FastAPI application."""
    runtime_settings = settings or Settings()

    workspace: ContextVar[Path] = ContextVar("workspace", default=runtime_settings.resolved_db_path)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        ensure_seeded_database(workspace.get())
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

    # The loopback Express bridge assigns the authenticated business ID.
    # Only the legacy demo uses the seeded database.
    @app.middleware("http")
    async def select_workspace(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        owner = request.headers.get("x-aastra-workspace")
        if not owner:
            return await call_next(request)
        if not re.fullmatch(r"[a-f0-9]{64}", owner) or request.url.path.rstrip("/") == "/api/demo/reset":
            return JSONResponse({"detail": "Invalid workspace operation."}, status_code=403)
        base = runtime_settings.resolved_db_path
        path = base.parent / (base.name + ".workspaces") / (owner + ".db")
        if not path.exists():
            with db_session(path) as conn:
                init_schema(conn)
        token = workspace.set(path)
        try:
            return await call_next(request)
        finally:
            workspace.reset(token)

    # Only the local development origin needs direct browser access.
    dev_origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=dev_origins,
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
        origin = _request.headers.get("origin", "")
        return JSONResponse(
            status_code=500,
            content=payload.model_dump(),
            headers={"Access-Control-Allow-Origin": origin} if origin in dev_origins else {},
        )

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    def health_check() -> HealthResponse:
        """Report SQLite readiness and active AI provider/model configuration."""
        db_ok = check_database_health(workspace.get())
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
        counts = reset_and_seed_database(workspace.get())
        return DemoResetResponse(
            status="ok",
            message="Factory demo database reset to minimal Nepal starting state.",
            seeded_counts=SeededCounts(**counts),
            starting_tier="Gold",
            hud_state="success",
            tts_text=(
                f"Demo factory data has been reset with {counts['inventory_items']} inventory "
                f"items, {counts['customers']} parties, and {counts['transactions']} transactions."
            ),
        )

    @app.get("/api/inventory", response_model=InventorySpaceResponse, tags=["Inventory Space"])
    def inventory_space() -> InventorySpaceResponse:
        """Return all Inventory Items grouped by category with low-stock flags."""
        return get_inventory_space(workspace.get())

    @app.post(
        "/api/inventory",
        response_model=InventoryItemResponse,
        status_code=201,
        tags=["Inventory Space"],
    )
    def add_inventory_item_direct(body: InventoryCreateRequest) -> InventoryItemResponse:
        """Create a new Inventory Item directly in SQLite."""
        return create_inventory_item(workspace.get(), body)

    @app.patch(
        "/api/inventory/{item_id:int}",
        response_model=InventoryItemResponse,
        tags=["Inventory Space"],
    )
    def patch_inventory_item_direct(
        item_id: int, body: InventoryUpdateRequest
    ) -> InventoryItemResponse:
        """Update stock quantity or details for an Inventory Item in SQLite."""
        return update_inventory_item(workspace.get(), item_id, body)

    @app.delete("/api/inventory/{item_id:int}", tags=["Inventory Space"])
    def delete_inventory_item_direct(item_id: int) -> dict[str, bool]:
        """Delete an Inventory Item from SQLite."""
        delete_inventory_item(workspace.get(), item_id)
        return {"ok": True}

    @app.get("/api/alerts", response_model=AlertsResponse, tags=["Alerts"])
    def active_alerts() -> AlertsResponse:
        """Return active unresolved low-stock, bill discrepancy, and Udharo alerts."""
        return get_active_alerts(workspace.get())

    @app.get("/api/customers", response_model=CustomersSpaceResponse, tags=["Customers Space"])
    def customers_space() -> CustomersSpaceResponse:
        """Return all Customer Spaces with Udharo balances and overall receivable total."""
        return get_customers_space(workspace.get())

    @app.post(
        "/api/customers",
        response_model=CustomerSummaryResponse,
        status_code=201,
        tags=["Customers Space"],
    )
    def create_customer_direct(body: CustomerCreateRequest) -> CustomerSummaryResponse:
        """Create or update a Customer Space directly in SQLite."""
        return create_or_update_customer(workspace.get(), body)

    @app.patch(
        "/api/customers/{customer_id}",
        response_model=CustomerSummaryResponse,
        tags=["Customers Space"],
    )
    def patch_customer_direct(
        customer_id: int, body: CustomerUpdateRequest
    ) -> CustomerSummaryResponse:
        """Update an existing Customer Space in SQLite."""
        return update_customer(workspace.get(), customer_id, body)

    @app.delete("/api/customers/{customer_id}", tags=["Customers Space"])
    def delete_customer_direct(customer_id: int) -> dict[str, bool]:
        """Delete a Customer Space from SQLite."""
        delete_customer(workspace.get(), customer_id)
        return {"ok": True}

    @app.get(
        "/api/customers/{customer_id}",
        response_model=CustomerDetailResponse,
        tags=["Customers Space"],
    )
    def customer_detail(customer_id: int) -> CustomerDetailResponse:
        """Return one Customer Space with itemized purchase and payment history."""
        return get_customer_detail(workspace.get(), customer_id)

    @app.post(
        "/api/customers/{customer_id}/payments",
        response_model=CustomerDetailResponse,
        status_code=201,
        tags=["Customers Space"],
    )
    def post_customer_payment_direct(
        customer_id: int, body: CustomerPaymentRequest
    ) -> CustomerDetailResponse:
        """Record an inline payment inside a Customer Space atomically."""
        return record_customer_payment(workspace.get(), customer_id, body)

    @app.get("/api/search", response_model=UnifiedSearchResponse, tags=["Search"])
    def unified_search(q: str = "") -> UnifiedSearchResponse:
        """Search across Inventory, Customers, Suppliers, and Finance Spaces."""
        return search_all_spaces(workspace.get(), q)

    @app.post("/api/chat", response_model=ChatResponse, tags=["AASTRA Brain"])
    def chat_with_aastra(body: ChatRequest) -> ChatResponse:
        """Ask AASTRA a question or auto-execute a clear single command with 1-click Undo."""
        return handle_chat_turn(
            workspace.get(),
            runtime_settings,
            message=body.message,
            session_id=body.session_id,
            customer_id=body.customer_id,
        )

    @app.post("/api/voice", response_model=ChatResponse, tags=["AASTRA Brain"])
    def voice_transcript_with_aastra(body: VoiceRequest) -> ChatResponse:
        """Thin voice-transcript wrapper running the exact same AASTRA Brain pipeline."""
        return handle_chat_turn(
            workspace.get(),
            runtime_settings,
            message=body.transcript,
            session_id=body.session_id,
        )

    @app.post(
        "/api/actions/{action_id}/confirm",
        response_model=ActionResolutionResponse,
        tags=["Confirmation Gate"],
    )
    def confirm_action(
        action_id: int,
        body: ConfirmActionRequest | None = None,
    ) -> ActionResolutionResponse:
        """Execute a staged Pending Action atomically in 1 click and return fresh state."""
        decisions = (
            [d.model_dump() for d in body.unmatched_decisions]
            if body is not None and body.unmatched_decisions
            else None
        )
        return confirm_pending_action(
            workspace.get(),
            action_id,
            unmatched_decisions=decisions,
            bill_mode=body.bill_mode if body is not None else None,
        )

    @app.post(
        "/api/actions/{action_id}/cancel",
        response_model=ActionResolutionResponse,
        tags=["Confirmation Gate"],
    )
    def cancel_action(action_id: int) -> ActionResolutionResponse:
        """Cancel a staged Pending Action cleanly without mutating any factory data."""
        return cancel_pending_action(workspace.get(), action_id)

    @app.post(
        "/api/actions/{action_id}/undo",
        response_model=ActionResolutionResponse,
        tags=["Confirmation Gate"],
    )
    def undo_action(action_id: int) -> ActionResolutionResponse:
        """Atomically reverse a previously confirmed action and return fresh state."""
        return undo_confirmed_action(workspace.get(), action_id)

    @app.get("/api/messages", response_model=MessagesOutboxResponse, tags=["Messages Outbox"])
    def messages_outbox() -> MessagesOutboxResponse:
        """Return drafted and sent WhatsApp, Email, and local messages."""
        return get_messages_outbox(workspace.get())

    @app.post("/api/bills/upload", response_model=BillUploadResponse, tags=["Suppliers Space"])
    async def upload_paper_bill(
        file: Annotated[UploadFile, File(...)],
    ) -> BillUploadResponse:
        """Scan a paper supplier Bill, audit math & duplicates, apply Smart Split, and stage approval."""
        file_bytes = await file.read(10 * 1024 * 1024 + 1)
        if len(file_bytes) > 10 * 1024 * 1024:
            raise StarletteHTTPException(status_code=413, detail="Upload a file of 10 MB or less.")
        return await run_in_threadpool(
            process_bill_upload,
            workspace.get(),
            runtime_settings,
            file_bytes=file_bytes,
            filename=file.filename or "bill.png",
            content_type=file.content_type or "",
        )

    @app.get(
        "/api/suggestions",
        response_model=BusinessPulseResponse,
        tags=["Business Pulse"],
    )
    def business_pulse_suggestions() -> BusinessPulseResponse:
        """Return prioritized, data-backed Business Pulse action cards from live SQLite data."""
        return get_business_pulse(workspace.get())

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
        return research_nepal_suppliers(workspace.get(), item)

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
            workspace.get(),
            tx_type=tx_type,
            audit_status=audit_status,
        )

    @app.post(
        "/api/transactions",
        response_model=TransactionItemResponse,
        status_code=201,
        tags=["Finance Space"],
    )
    def create_transaction_direct(body: TransactionCreateRequest) -> TransactionItemResponse:
        """Create a manual ledger transaction directly in SQLite."""
        return create_manual_transaction(workspace.get(), body)

    @app.delete("/api/transactions/{tx_id}", tags=["Finance Space"])
    def delete_transaction_direct(tx_id: int) -> dict[str, bool]:
        """Delete a transaction from SQLite and refresh operational alerts."""
        delete_transaction(workspace.get(), tx_id)
        return {"ok": True}

    @app.get(
        "/api/finance/loan-readiness",
        response_model=LoanReadinessResponse,
        tags=["Finance Space"],
    )
    def finance_loan_readiness() -> LoanReadinessResponse:
        """Compute the deterministic NPR Loan-Readiness Report, tier, and credit estimate."""
        return get_loan_readiness_report(workspace.get())

    return app


app = create_app()

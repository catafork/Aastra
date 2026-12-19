"""End-to-end HTTP tests for Ticket 04: Gemini 2.5 Flash-Lite, Fallback, Grounded Matching & Paid-by-Default."""

from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path
from typing import Any, Self

import pytest
from fastapi.testclient import TestClient

from aastra.config import Settings
from aastra.main import create_app


class _FakeHttpResponse(io.BytesIO):
    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


def test_default_ai_config_uses_gemini_2_5_flash_lite_with_flash_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Default Settings use gemini-2.5-flash-lite primary and gemini-2.5-flash fallback."""
    for env_key in (
        "LLM_PROVIDER",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "VISION_MODEL",
        "LLM_FALLBACK_MODEL",
    ):
        monkeypatch.delenv(env_key, raising=False)

    settings = Settings(_env_file=None, aastra_db_path=str(tmp_path / "defaults.db"))  # type: ignore[call-arg]
    assert settings.llm_model == "gemini-2.5-flash-lite"
    assert settings.vision_model == "gemini-2.5-flash-lite"
    assert settings.llm_fallback_model == "gemini-2.5-flash"

    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        health = client.get("/health").json()
        assert health["llm_model"] == "gemini-2.5-flash-lite"
        assert health["vision_model"] == "gemini-2.5-flash-lite"


@pytest.mark.parametrize("error_code", [429, 503])
def test_chat_and_vision_retry_once_against_fallback_model_on_429_or_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error_code: int
) -> None:
    """When primary model returns 429 or 503, AIClient retries once against LLM_FALLBACK_MODEL."""
    called_models: list[str] = []

    def fake_urlopen(req: Any, timeout: int = 30) -> _FakeHttpResponse:
        payload = json.loads(req.data.decode("utf-8"))
        model = str(payload["model"])
        called_models.append(model)
        if len(called_models) == 1:
            raise urllib.error.HTTPError(
                url=str(req.full_url),
                code=error_code,
                msg="Temporary rate limit / unavailable",
                hdrs=None,  # type: ignore[arg-type]
                fp=io.BytesIO(b'{"error":"overloaded"}'),
            )
        # Second attempt succeeds (either chat reply or vision JSON)
        if "image_url" in json.dumps(payload):
            content = json.dumps(
                {
                    "vendor_name": "Fallback Supplier",
                    "bill_number": f"FB-{error_code}",
                    "bill_date": "2026-12-19",
                    "line_items": [
                        {
                            "name": "Frooti Pack",
                            "quantity": 5,
                            "unit_price": 95,
                            "printed_line_total": 475,
                        }
                    ],
                    "printed_subtotal": 475,
                    "tax": 0,
                    "printed_total": 475,
                }
            )
        else:
            content = "Fallback model answered cleanly."
        body = {"choices": [{"message": {"content": content}}]}
        return _FakeHttpResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        llm_provider="cloud",
        llm_base_url="https://openrouter.ai/api/v1",
        llm_api_key="sk-or-test-key",
        llm_model="gemini-2.5-flash-lite",
        vision_model="gemini-2.5-flash-lite",
        llm_fallback_model="gemini-2.5-flash",
        aastra_db_path=str(tmp_path / f"fallback_{error_code}.db"),
    )

    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        # 1. Chat fallback on 429/503
        chat_res = client.post("/api/chat", json={"message": "Give me a quick business tip"})
        assert chat_res.status_code == 200
        assert "Fallback model answered cleanly." in chat_res.json()["reply"]
        assert called_models == ["gemini-2.5-flash-lite", "gemini-2.5-flash"]

        # 2. Vision fallback on 429/503
        called_models.clear()
        minimal_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        bill_res = client.post(
            "/api/bills/upload",
            files={"file": ("bill.png", minimal_png, "image/png")},
        )
        assert bill_res.status_code == 200
        assert bill_res.json()["extracted"]["vendor_name"] == "Fallback Supplier"
        assert called_models == ["gemini-2.5-flash-lite", "gemini-2.5-flash"]


def test_grounded_matching_strips_container_noise_preserves_units_and_converts_dozens(
    client: TestClient,
) -> None:
    """Natural phrases match real SQLite items, preserve true units, handle typos, and convert dozens."""
    # 1. "Nitin bought 15 dozens of biscuits" -> 180 packet of Biscuits (Rs. 4,500), Paid by default
    r1 = client.post("/api/chat", json={"message": "Nitin bought 15 dozens of biscuits"}).json()
    a1 = r1["pending_action"]
    assert a1 is not None, r1["reply"]
    assert a1["diff_preview"]["item_name"] == "Biscuits"
    assert a1["diff_preview"]["unit"] == "packet"
    assert a1["diff_preview"]["total_amount_npr"] == 4500.0
    assert a1["diff_preview"]["quantity_before"] - a1["diff_preview"]["quantity_after"] == 180.0
    assert a1["diff_preview"]["payment_status"] == "paid"
    assert a1["diff_preview"]["paid_amount_npr"] == 4500.0
    assert a1["diff_preview"]["udharo_amount_npr"] == 0.0
    assert client.post(f"/api/actions/{a1['id']}/confirm").status_code == 200

    # 2. "Ramesh bought 5 packets of biscuits" -> 5 packet of Biscuits (Rs. 125)
    r2 = client.post("/api/chat", json={"message": "Ramesh bought 5 packets of biscuits"}).json()
    a2 = r2["pending_action"]
    assert a2 is not None, r2["reply"]
    assert a2["diff_preview"]["item_name"] == "Biscuits"
    assert a2["diff_preview"]["unit"] == "packet"
    assert a2["diff_preview"]["total_amount_npr"] == 125.0
    assert client.post(f"/api/actions/{a2['id']}/confirm").status_code == 200

    # 3. "Nitin bought 5 Whole Milk Gallon" -> matches Whole Milk and preserves true unit "Gallon"
    r3 = client.post("/api/chat", json={"message": "Nitin bought 5 Whole Milk Gallon"}).json()
    a3 = r3["pending_action"]
    assert a3 is not None, r3["reply"]
    assert a3["diff_preview"]["item_name"] == "Whole Milk"
    assert a3["diff_preview"]["unit"] == "Gallon"
    assert "packet" not in r3["reply"].lower()
    assert "gallon" in r3["reply"].lower()
    assert a3["diff_preview"]["total_amount_npr"] == 1750.0
    assert client.post(f"/api/actions/{a3['id']}/confirm").status_code == 200

    # 4. Container filler noise + singular + minor typo ("pieces of biscuit", "packets of biscuts", "boxes of Frooti")
    for prompt, expected_item, expected_unit, expected_qty in [
        ("Nitin bought 2 pieces of biscuit", "Biscuits", "packet", 2.0),
        ("Nitin bought 3 packets of biscuts", "Biscuits", "packet", 3.0),
        ("Ramesh bought 2 boxes of Frooti", "Frooti Pack", "pack", 2.0),
        ("Nitin bought 2 gallons of whole milk", "Whole Milk", "Gallon", 2.0),
    ]:
        resp = client.post("/api/chat", json={"message": prompt}).json()
        action = resp["pending_action"]
        assert action is not None, f"Failed for '{prompt}': {resp['reply']}"
        assert action["diff_preview"]["item_name"] == expected_item
        assert action["diff_preview"]["unit"] == expected_unit
        assert (
            round(action["diff_preview"]["quantity_before"] - action["diff_preview"]["quantity_after"], 2)
            == expected_qty
        )
        assert client.post(f"/api/actions/{action['id']}/cancel").status_code == 200


def test_paid_by_default_without_udharo_and_explicit_credit_or_partial_payment(
    client: TestClient,
) -> None:
    """Default sales are Paid (Cash) with no mention of Udharo; explicit credit/partial uses Balance Due."""
    customers = client.get("/api/customers").json()["customers"]
    nitin = next(c for c in customers if c["name"] == "Nitin Sharma")

    # 1. Default sale (no credit wording) -> Paid (Cash), balance_due remains 0, zero "Udharo" text
    paid_stage = client.post(
        "/api/chat", json={"message": "Nitin bought 2 Whole Milk Gallon"}
    ).json()
    assert "udharo" not in paid_stage["reply"].lower()
    assert "udharo" not in paid_stage["tts_text"].lower()
    paid_action = paid_stage["pending_action"]
    assert paid_action is not None
    assert paid_action["diff_preview"]["customer_name"] == "Nitin Sharma"
    assert paid_action["diff_preview"]["payment_status"] == "paid"
    assert paid_action["diff_preview"]["paid_amount_npr"] == 700.0
    assert paid_action["diff_preview"]["udharo_amount_npr"] == 0.0

    paid_confirm = client.post(f"/api/actions/{paid_action['id']}/confirm").json()
    assert "udharo" not in paid_confirm["tts_text"].lower()
    assert "/" not in paid_stage["tts_text"] and "(" not in paid_stage["tts_text"]
    assert "/" not in paid_confirm["tts_text"] and "(" not in paid_confirm["tts_text"]

    nitin_after_paid = client.get(f"/api/customers/{nitin['id']}").json()
    assert nitin_after_paid["balance_due"] == 0.0
    assert nitin_after_paid["total_bought"] == 2600.0
    assert nitin_after_paid["total_paid"] == 2600.0

    # 2. Explicit credit ("on credit") -> records Credit / Balance Due cleanly without "Udharo"
    credit_stage = client.post(
        "/api/chat", json={"message": "Nitin Sharma bought 2 Whole Milk Gallon on credit"}
    ).json()
    assert "udharo" not in credit_stage["reply"].lower()
    assert "credit" in credit_stage["reply"].lower() or "balance due" in credit_stage["reply"].lower()
    credit_action = credit_stage["pending_action"]
    assert credit_action is not None
    assert credit_action["diff_preview"]["payment_status"] == "udharo"
    assert credit_action["diff_preview"]["paid_amount_npr"] == 0.0
    assert credit_action["diff_preview"]["udharo_amount_npr"] == 700.0

    credit_confirm = client.post(f"/api/actions/{credit_action['id']}/confirm").json()
    assert "udharo" not in credit_confirm["tts_text"].lower()
    assert "/" not in credit_confirm["tts_text"]
    assert "balance due" in credit_confirm["tts_text"].lower() or "credit" in credit_confirm["tts_text"].lower()

    # 3. Explicit partial payment ("paid Rs. 500 rest on credit") -> 5 * 350 = 1750, paid 500, due 1250
    partial_stage = client.post(
        "/api/chat",
        json={"message": "Nitin Sharma bought 5 Whole Milk Gallon paid Rs. 500 rest on credit"},
    ).json()
    assert "udharo" not in partial_stage["reply"].lower()
    partial_action = partial_stage["pending_action"]
    assert partial_action is not None
    assert partial_action["diff_preview"]["payment_status"] == "partial"
    assert partial_action["diff_preview"]["paid_amount_npr"] == 500.0
    assert partial_action["diff_preview"]["udharo_amount_npr"] == 1250.0

    partial_confirm = client.post(f"/api/actions/{partial_action['id']}/confirm").json()
    assert "udharo" not in partial_confirm["tts_text"].lower()

    nitin_final = client.get(f"/api/customers/{nitin['id']}").json()
    assert nitin_final["balance_due"] == 1950.0  # 700 + 1250
    assert nitin_final["total_paid"] == 3100.0  # 2600 + 500

    # 4. "unpaid" and "debt" keywords also trigger explicit credit tracking
    for phrase in (
        "Ramesh Traders bought 2 packets of biscuits unpaid",
        "Himalayan Mart bought 4 packets of biscuits as debt",
    ):
        resp = client.post("/api/chat", json={"message": phrase}).json()
        act = resp["pending_action"]
        assert act is not None, resp["reply"]
        assert act["diff_preview"]["payment_status"] == "udharo"
        assert "udharo" not in resp["reply"].lower()
        assert client.post(f"/api/actions/{act['id']}/cancel").status_code == 200


def test_negative_stock_sale_is_blocked_immediately_with_live_quantity_and_unit(
    client: TestClient,
) -> None:
    """Selling more than live SQLite stock is blocked immediately with exact remaining qty & unit."""
    # Seeded Whole Milk has 24 Gallon in stock.
    resp = client.post(
        "/api/chat",
        json={"message": "Nitin Sharma bought 50 Whole Milk Gallon"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["pending_action"] is None
    assert body["hud_state"] == "alert"
    assert "24" in body["reply"]
    assert "gallon" in body["reply"].lower()
    assert "udharo" not in body["reply"].lower()

    # Inventory remains unchanged at 24 Gallon and zero new transactions were recorded.
    items = [
        item
        for group in client.get("/api/inventory").json()["categories"]
        for item in group["items"]
    ]
    milk = next(item for item in items if item["name"] == "Whole Milk")
    assert milk["quantity"] == 24.0
    assert len(client.get("/api/transactions").json()["transactions"]) == 5




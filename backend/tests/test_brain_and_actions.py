"""End-to-end tests for Ticket 03: AASTRA Brain, 1-Click Confirmation Gate & Spoken Replies."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Self

import pytest
from fastapi.testclient import TestClient

from aastra.config import Settings
from aastra.main import create_app
from tests.test_foundation import assert_valid_spoken_fields


def test_read_only_questions_execute_immediately_with_live_sqlite_data(
    client: TestClient,
) -> None:
    stock_resp = client.post("/api/chat", json={"message": "How many packs of Frooti do we have?"})
    assert stock_resp.status_code == 200
    stock_data = stock_resp.json()
    assert_valid_spoken_fields(stock_data)
    assert stock_data["pending_action"] is None
    assert "48" in stock_data["reply"]
    assert "Frooti" in stock_data["reply"]

    alerts_resp = client.post("/api/chat", json={"message": "What are my active low stock alerts?"})
    assert alerts_resp.status_code == 200
    alerts_data = alerts_resp.json()
    assert_valid_spoken_fields(alerts_data)
    assert alerts_data["pending_action"] is None
    assert "low" in alerts_data["reply"].lower()

    customer_resp = client.post(
        "/api/chat", json={"message": "How much udharo does Sita Kirana Store owe?"}
    )
    assert customer_resp.status_code == 200
    customer_data = customer_resp.json()
    assert_valid_spoken_fields(customer_data)
    assert customer_data["pending_action"] is None
    assert "1,450" in customer_data["reply"] or "1450" in customer_data["reply"]
    assert customer_data["customer_reminder"] is not None
    assert customer_data["customer_reminder"]["customer_name"] == "Sita Kirana Store"
    assert customer_data["customer_reminder"]["udharo_balance"] == 1450.0


def test_full_ramesh_udharo_lifecycle_end_to_end(client: TestClient) -> None:
    # 1. Stage credit sale for Ramesh Traders (12 packs of Frooti on Udharo -> 12 * 120 = Rs. 1,440)
    stage_resp = client.post(
        "/api/chat",
        json={"message": "Ramesh Traders took 12 packs of Frooti on udharo", "session_id": "demo"},
    )
    assert stage_resp.status_code == 200
    stage_data = stage_resp.json()
    assert_valid_spoken_fields(stage_data)
    assert stage_data["hud_state"] == "awaiting_confirmation"
    pending = stage_data["pending_action"]
    assert pending is not None
    assert pending["action_type"] == "log_sale"
    assert pending["status"] == "pending"
    assert "1,440 rupees" in stage_data["tts_text"].lower()

    # Verify zero mutation before confirmation
    inv_before = client.get("/api/inventory").json()
    frooti_before = next(
        item
        for group in inv_before["categories"]
        for item in group["items"]
        if item["name"] == "Frooti Pack"
    )
    assert frooti_before["quantity"] == 48.0

    # 2. 1-click confirm (no body required)
    confirm_resp = client.post(f"/api/actions/{pending['id']}/confirm")
    assert confirm_resp.status_code == 200
    confirm_data = confirm_resp.json()
    assert_valid_spoken_fields(confirm_data)
    assert confirm_data["status"] == "confirmed"
    assert confirm_data["hud_state"] == "success"
    assert confirm_data["dashboard_state"]["inventory_summary"]["total_items"] == 5
    # Total factory udharo increased from 1,450 to 2,890
    assert confirm_data["dashboard_state"]["customers_summary"]["total_udharo_receivable_npr"] == 2890.0

    # Verify Frooti stock deducted to 36 and Ramesh Traders Customer Space updated
    inv_after = client.get("/api/inventory").json()
    frooti_after = next(
        item
        for group in inv_after["categories"]
        for item in group["items"]
        if item["name"] == "Frooti Pack"
    )
    assert frooti_after["quantity"] == 36.0

    customers = client.get("/api/customers").json()["customers"]
    ramesh = next(c for c in customers if c["name"] == "Ramesh Traders")
    assert ramesh["udharo_balance"] == 1440.0

    # 3. Mentioning Ramesh Traders again triggers automatic unpaid Udharo reminder
    mention_resp = client.post(
        "/api/chat",
        json={"message": "Ramesh Traders just walked in, how many Frooti do we have left?"},
    )
    assert mention_resp.status_code == 200
    mention_data = mention_resp.json()
    assert_valid_spoken_fields(mention_data)
    assert mention_data["pending_action"] is None
    reminder = mention_data["customer_reminder"]
    assert reminder is not None
    assert reminder["customer_name"] == "Ramesh Traders"
    assert reminder["udharo_balance"] == 1440.0
    assert "Frooti" in reminder["reminder_text"]
    assert "1,440" in mention_data["reply"] or "1,440" in mention_data["tts_text"]

    # 4. Record partial payment of Rs. 500 from Ramesh Traders
    pay_stage = client.post(
        "/api/chat",
        json={"message": "Ramesh Traders paid 500 rupees towards his udharo"},
    )
    assert pay_stage.status_code == 200
    pay_data = pay_stage.json()
    assert pay_data["hud_state"] == "awaiting_confirmation"
    pay_action = pay_data["pending_action"]
    assert pay_action is not None
    assert pay_action["action_type"] == "record_payment"

    pay_confirm = client.post(f"/api/actions/{pay_action['id']}/confirm")
    assert pay_confirm.status_code == 200
    pay_confirm_data = pay_confirm.json()
    assert_valid_spoken_fields(pay_confirm_data)
    assert pay_confirm_data["status"] == "confirmed"
    assert pay_confirm_data["hud_state"] == "success"

    ramesh_detail = client.get(f"/api/customers/{ramesh['id']}").json()
    assert ramesh_detail["customer"]["udharo_balance"] == 940.0
    assert len(ramesh_detail["payment_history"]) == 1
    assert ramesh_detail["payment_history"][0]["paid_amount"] == 500.0


def test_negative_stock_guard_blocks_confirm_when_stock_drops_after_staging(
    client: TestClient,
) -> None:
    # Stage sale of 40 packs of Frooti (48 available at staging time)
    first_stage = client.post(
        "/api/chat",
        json={"message": "Ramesh Traders took 40 packs of Frooti on udharo"},
    ).json()
    first_action_id = first_stage["pending_action"]["id"]

    # Stage & confirm another sale of 20 packs first (drops Frooti from 48 -> 28)
    second_stage = client.post(
        "/api/chat",
        json={"message": "Nitin Sharma bought 20 packs of Frooti paid cash"},
    ).json()
    second_confirm = client.post(f"/api/actions/{second_stage['pending_action']['id']}/confirm")
    assert second_confirm.status_code == 200

    # Now confirming the first 40-pack sale must be blocked (28 < 40) with 409 Conflict
    blocked = client.post(f"/api/actions/{first_action_id}/confirm")
    assert blocked.status_code == 409
    blocked_data = blocked.json()
    assert blocked_data["error"] == "conflict_error"
    assert "insufficient stock" in blocked_data["detail"].lower()
    assert_valid_spoken_fields(blocked_data)

    # Stock remains 28 (never negative) and Ramesh Traders Udharo remains 0
    inv = client.get("/api/inventory").json()
    frooti = next(
        item
        for g in inv["categories"]
        for item in g["items"]
        if item["name"] == "Frooti Pack"
    )
    assert frooti["quantity"] == 28.0
    customers = client.get("/api/customers").json()["customers"]
    ramesh = next(c for c in customers if c["name"] == "Ramesh Traders")
    assert ramesh["udharo_balance"] == 0.0


def test_cancel_pending_action_leaves_all_data_untouched(client: TestClient) -> None:
    before_inv = client.get("/api/inventory").json()
    before_customers = client.get("/api/customers").json()
    before_messages = client.get("/api/messages").json()

    staged = client.post(
        "/api/chat",
        json={"message": "Ramesh took 10 packs of Frooti on udharo"},
    ).json()
    action_id = staged["pending_action"]["id"]

    cancel_resp = client.post(f"/api/actions/{action_id}/cancel")
    assert cancel_resp.status_code == 200
    cancel_data = cancel_resp.json()
    assert_valid_spoken_fields(cancel_data)
    assert cancel_data["status"] == "cancelled"
    assert cancel_data["action"]["status"] == "cancelled"

    # Re-confirming a cancelled action returns 409 Conflict
    replay = client.post(f"/api/actions/{action_id}/confirm")
    assert replay.status_code == 409

    assert client.get("/api/inventory").json() == before_inv
    assert client.get("/api/customers").json() == before_customers
    assert client.get("/api/messages").json() == before_messages


def test_messages_outbox_logs_confirmed_whatsapp_email_and_local_messages(
    client: TestClient,
) -> None:
    prompts = [
        ("Send a WhatsApp reminder to Sita Kirana Store about her udharo", "whatsapp"),
        ("Email Himalayan Beverage Distributors to restock Real Apple Juice", "email"),
        ("Draft a message to Ramesh about new Frooti stock", "local"),
    ]

    for prompt, expected_channel in prompts:
        staged = client.post("/api/chat", json={"message": prompt}).json()
        assert staged["hud_state"] == "awaiting_confirmation"
        action = staged["pending_action"]
        assert action is not None
        assert action["action_type"] == "send_message"
        assert action["diff_preview"]["channel"] == expected_channel

        confirmed = client.post(f"/api/actions/{action['id']}/confirm")
        assert confirmed.status_code == 200
        assert confirmed.json()["hud_state"] == "success"

    outbox = client.get("/api/messages")
    assert outbox.status_code == 200
    outbox_data = outbox.json()
    assert_valid_spoken_fields(outbox_data)
    assert outbox_data["summary"]["total_messages"] == 3
    assert outbox_data["summary"]["sent_count"] == 3
    assert outbox_data["summary"]["by_channel"]["whatsapp"] == 1
    assert outbox_data["summary"]["by_channel"]["email"] == 1
    assert outbox_data["summary"]["by_channel"]["local"] == 1
    assert all(msg["status"] == "sent" and msg["sent_at"] is not None for msg in outbox_data["messages"])


def test_voice_transcript_wrapper_and_stock_update_alert_refresh(client: TestClient) -> None:
    # Voice wrapper runs the exact same AASTRA Brain pipeline
    voice_resp = client.post(
        "/api/voice",
        json={"transcript": "Add 20 packets of Wai Wai Noodles", "session_id": "voice-1"},
    )
    assert voice_resp.status_code == 200
    voice_data = voice_resp.json()
    assert_valid_spoken_fields(voice_data)
    assert voice_data["hud_state"] == "awaiting_confirmation"
    action = voice_data["pending_action"]
    assert action is not None
    assert action["action_type"] == "update_stock"

    # Confirming raises Wai Wai Noodles from 12 -> 32 (above threshold 20), resolving its low-stock alert
    confirm_resp = client.post(f"/api/actions/{action['id']}/confirm")
    assert confirm_resp.status_code == 200
    confirm_data = confirm_resp.json()
    assert_valid_spoken_fields(confirm_data)
    assert confirm_data["dashboard_state"]["inventory_summary"]["low_stock_count"] == 1
    assert confirm_data["dashboard_state"]["alerts_summary"]["by_type"]["low_stock"] == 1


def test_pluggable_ai_client_supports_cloud_tool_calls_and_local_json_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_urls: list[str] = []

    class FakeHttpResponse(io.BytesIO):
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            self.close()

    # 1. Cloud provider returning native OpenAI tool_calls
    def fake_cloud_urlopen(req: Any, timeout: int = 30) -> FakeHttpResponse:
        captured_urls.append(str(req.full_url))
        assert req.get_header("Authorization") == "Bearer test-cloud-key"
        body = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "get_inventory",
                                    "arguments": json.dumps({"item_query": "Frooti"}),
                                }
                            }
                        ],
                    }
                }
            ]
        }
        return FakeHttpResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_cloud_urlopen)
    cloud_settings = Settings(
        llm_provider="cloud",
        llm_base_url="https://api.example.com/v1",
        llm_api_key="test-cloud-key",
        llm_model="gemini-2.5-flash",
        aastra_db_path=str(tmp_path / "cloud.db"),
    )
    with TestClient(create_app(cloud_settings), raise_server_exceptions=False) as cloud_client:
        resp = cloud_client.post("/api/chat", json={"message": "check frooti"})
        assert resp.status_code == 200
        data = resp.json()
        assert "48" in data["reply"]
        assert_valid_spoken_fields(data)
    assert captured_urls[-1] == "https://api.example.com/v1/chat/completions"

    # 2. Local provider returning JSON-output fallback in content (no native tool_calls)
    def fake_local_urlopen(req: Any, timeout: int = 30) -> FakeHttpResponse:
        captured_urls.append(str(req.full_url))
        body = {
            "choices": [
                {
                    "message": {
                        "content": '```json\n{"tool": "get_low_stock_alerts", "arguments": {}}\n```'
                    }
                }
            ]
        }
        return FakeHttpResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_local_urlopen)
    local_settings = Settings(
        llm_provider="local",
        llm_base_url="http://127.0.0.1:8080/v1",
        llm_api_key="",
        llm_model="local-qwen",
        aastra_db_path=str(tmp_path / "local.db"),
    )
    with TestClient(create_app(local_settings), raise_server_exceptions=False) as local_client:
        resp = local_client.post("/api/chat", json={"message": "alerts?"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["hud_state"] == "alert"
        assert "active alerts" in data["reply"].lower()
        assert_valid_spoken_fields(data)
    assert captured_urls[-1] == "http://127.0.0.1:8080/v1/chat/completions"


def test_edge_cases_whitespace_overlapping_customer_and_invalid_tool_args(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Whitespace-only message and transcript return 422 validation_error
    blank_chat = client.post("/api/chat", json={"message": "   "})
    assert blank_chat.status_code == 422
    assert blank_chat.json()["error"] == "validation_error"

    blank_voice = client.post("/api/voice", json={"transcript": "   "})
    assert blank_voice.status_code == 422
    assert blank_voice.json()["error"] == "validation_error"

    # 2. New customer with overlapping prefix ("Ramesh Sharma") is not merged into "Ramesh"
    stage_sharma = client.post(
        "/api/chat",
        json={"message": "Ramesh Sharma took 2 packs of Frooti on udharo"},
    )
    assert stage_sharma.status_code == 200
    sharma_action = stage_sharma.json()["pending_action"]
    assert sharma_action is not None
    assert sharma_action["diff_preview"]["customer_name"] == "Ramesh Sharma"

    # 3. Non-numeric LLM tool argument returns graceful 200 clarification instead of 500
    class FakeHttpResponse(io.BytesIO):
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            self.close()

    def fake_bad_args_urlopen(_req: Any, timeout: int = 30) -> FakeHttpResponse:
        body = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "log_sale",
                                    "arguments": json.dumps(
                                        {
                                            "customer_name": "Ramesh",
                                            "item_name": "Frooti",
                                            "quantity": "twelve",
                                            "payment_status": "udharo",
                                        }
                                    ),
                                }
                            }
                        ],
                    }
                }
            ]
        }
        return FakeHttpResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", fake_bad_args_urlopen)
    cloud_settings = Settings(
        llm_provider="cloud",
        llm_base_url="https://api.example.com/v1",
        llm_api_key="test-key",
        aastra_db_path=str(tmp_path / "bad_args.db"),
    )
    with TestClient(create_app(cloud_settings), raise_server_exceptions=False) as cloud_client:
        resp = cloud_client.post("/api/chat", json={"message": "Ramesh took twelve Frooti"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["hud_state"] == "alert"
        assert data["pending_action"] is None
        assert_valid_spoken_fields(data)


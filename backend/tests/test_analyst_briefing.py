"""Phase 1 feedback loop & regression tests for Top-Analyst AASTRA Insights & Structured Output."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

MARKDOWN_RE = re.compile(r"[`*_#]|\[[^\]]+\]\([^)]+\)")


def test_business_pulse_returns_structured_analyst_brief_not_semicolon_wall(
    client: TestClient,
) -> None:
    """Asking for suggestions/business pulse returns a structured analyst brief, not a flat semicolon wall."""
    resp = client.post(
        "/api/chat",
        json={"message": "give me business suggestions", "session_id": "analyst-loop"},
    )
    assert resp.status_code == 200
    body = resp.json()

    # Symptom check: must NOT dump a raw semicolon-joined parenthetical wall in reply.
    assert "); " not in body["reply"], f"Reply is still a flat semicolon wall: {body['reply']!r}"
    assert not MARKDOWN_RE.search(body["tts_text"]), "tts_text must remain clean spoken text"

    # Must return structured top-analyst payload for rich visual rendering.
    analysis = body.get("analysis")
    assert analysis is not None, "ChatResponse must include structured `analysis` payload"
    assert analysis["title"]
    assert analysis["headline"]
    assert len(analysis["metrics"]) >= 3

    insights = analysis["insights"]
    assert len(insights) >= 3
    for card in insights:
        assert card["priority"] in {"critical", "high", "medium", "opportunity"}
        assert card["title"]
        assert card["detail"]
        assert card["recommendation"]
        assert card["impact_label"]
        assert card["suggested_prompt"]

    # Must cover low-stock restock economics, Udharo cash recovery, and margin/top-mover insight.
    categories = {c["category"] for c in insights}
    assert "restock" in categories
    assert "udharo" in categories or "cashflow" in categories
    assert "growth" in categories or "margin" in categories


def test_inventory_summary_returns_deep_stock_analyst_brief(client: TestClient) -> None:
    """Asking for a stock/inventory summary gives rich item-level & valuation analysis, not 1 bare sentence."""
    resp = client.post(
        "/api/chat",
        json={"message": "give me the summary of the stock/inventory", "session_id": "analyst-loop"},
    )
    assert resp.status_code == 200
    body = resp.json()

    analysis = body.get("analysis")
    assert analysis is not None, "Inventory summary must include structured `analysis` payload"
    assert len(analysis["metrics"]) >= 3
    assert len(analysis["insights"]) >= 2

    # Must quantify retail value / margin potential and flag specific low-stock SKUs with reorder quantities.
    metric_labels = " ".join(m["label"].lower() for m in analysis["metrics"])
    assert "stock" in metric_labels or "cost" in metric_labels or "value" in metric_labels
    assert any(
        "oil" in c["title"].lower() or "wai wai" in c["title"].lower() or "restock" in c["category"]
        for c in analysis["insights"]
    )


def test_financial_loan_and_supplier_queries_return_structured_analyst_briefs(
    client: TestClient,
) -> None:
    """Financial summary, loan readiness, and supplier quotes all return structured analyst briefs."""
    fin = client.post(
        "/api/chat",
        json={"message": "how is my profit and cash flow?", "session_id": "analyst-loop"},
    )
    assert fin.status_code == 200
    assert fin.json()["analysis"]["kind"] == "financial_summary"
    assert len(fin.json()["analysis"]["metrics"]) == 4
    assert len(fin.json()["analysis"]["insights"]) >= 2

    loan = client.post(
        "/api/chat",
        json={"message": "check my loan readiness", "session_id": "analyst-loop"},
    )
    assert loan.status_code == 200
    assert loan.json()["analysis"]["kind"] == "loan_readiness"
    assert len(loan.json()["analysis"]["metrics"]) == 4

    sup = client.post(
        "/api/chat",
        json={"message": "Compare supplier prices for Frooti Pack", "session_id": "analyst-loop"},
    )
    assert sup.status_code == 200
    assert sup.json()["analysis"]["kind"] == "supplier_research"
    assert len(sup.json()["analysis"]["insights"]) >= 1


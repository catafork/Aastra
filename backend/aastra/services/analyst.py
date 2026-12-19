"""Top-Analyst structured briefing engine computed deterministically from live SQLite data."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from aastra.db import db_session
from aastra.formatting import format_npr, format_qty
from aastra.schemas import (
    AlertResponse,
    AnalystBrief,
    AnalystInsight,
    AnalystMetric,
    AnalystPriority,
    BusinessPulseResponse,
    SupplierResearchResponse,
)
from aastra.services.finance import compute_financial_kpis, get_loan_readiness_report
from aastra.services.inventory import get_inventory_space
from aastra.services.suggestions import get_business_pulse


def _recommended_reorder_qty(quantity: float, reorder_threshold: float) -> float:
    if reorder_threshold <= 0:
        return 10.0
    target = reorder_threshold * 2.0
    return float(math.ceil(max(target - quantity, reorder_threshold)))


def _margin_pct(unit_cost: float, selling_price: float) -> float:
    if selling_price <= 0:
        return 0.0
    return round(((selling_price - unit_cost) / selling_price) * 100.0, 1)


def _load_financial_kpis(db_path: Path) -> dict[str, float]:
    with db_session(db_path) as conn:
        tx_rows = conn.execute(
            "SELECT type, total_amount, paid_amount, cost_of_goods_sold, items_json, audit_notes "
            "FROM transactions"
        ).fetchall()
    return compute_financial_kpis(tx_rows)


def build_business_pulse_brief(
    db_path: Path,
    pulse: BusinessPulseResponse | None = None,
) -> AnalystBrief:
    """Build a CFO/COO-grade executive briefing from live stock, sales, COGS, cash, and Udharo."""
    live_pulse = pulse or get_business_pulse(db_path)
    inv_space = get_inventory_space(db_path)
    kpis = _load_financial_kpis(db_path)
    loan = get_loan_readiness_report(db_path)

    with db_session(db_path) as conn:
        inv_rows = conn.execute(
            """
            SELECT id, sku, name, category, quantity, unit, reorder_threshold,
                   unit_cost, selling_price, supplier_name
            FROM inventory
            ORDER BY name ASC
            """
        ).fetchall()

    inv_by_id: dict[int, dict[str, Any]] = {int(r["id"]): dict(r) for r in inv_rows}
    inv_by_lower: dict[str, dict[str, Any]] = {str(r["name"]).lower(): dict(r) for r in inv_rows}

    net_sales = kpis["net_sales_npr"]
    est_profit = kpis["estimated_profit_npr"]
    net_cash = kpis["net_cash_flow_npr"]
    gross_margin_pct = (
        round(((net_sales - kpis["cost_of_goods_sold_npr"]) / net_sales) * 100.0, 1)
        if net_sales > 0
        else 0.0
    )

    total_reorder_cost = 0.0
    low_stock_cards = [s for s in live_pulse.suggestions if s.category == "low_stock"]
    for card in low_stock_cards:
        total_reorder_cost += float(card.metrics.get("estimated_reorder_cost_npr") or 0.0)
    total_reorder_cost = round(total_reorder_cost, 2)

    total_udharo = live_pulse.summary.total_udharo_receivable_npr
    low_count = live_pulse.summary.low_stock_items_count

    metrics = [
        AnalystMetric(
            label="Net Sales",
            value=format_npr(net_sales),
            subtext=f"{gross_margin_pct:.0f}% gross margin" if net_sales > 0 else "No sales logged yet",
            tone="positive" if net_sales > 0 else "neutral",
        ),
        AnalystMetric(
            label="Est. Profit",
            value=format_npr(est_profit),
            subtext=f"Cash flow {format_npr(net_cash)}",
            tone="positive" if est_profit > 0 else ("danger" if est_profit < 0 else "neutral"),
        ),
        AnalystMetric(
            label="Stock Asset",
            value=format_npr(inv_space.summary.total_inventory_value_npr),
            subtext=f"{low_count} low-stock SKU{'s' if low_count != 1 else ''}"
            if low_count > 0
            else "All stock healthy",
            tone="warning" if low_count > 0 else "positive",
        ),
        AnalystMetric(
            label="Open Udharo",
            value=format_npr(total_udharo),
            subtext=f"{loan.tier} tier · {loan.record_hygiene_score}/100 hygiene",
            tone="warning" if total_udharo > 0 else "positive",
        ),
    ]

    insights: list[AnalystInsight] = []

    # 1. Bill discrepancies -> direct Loan Hygiene impact
    for card in live_pulse.suggestions:
        if card.category != "bill_discrepancy":
            continue
        insights.append(
            AnalystInsight(
                priority="critical",
                category="hygiene",
                title=card.title,
                detail=card.description,
                impact_label=f"Hygiene {loan.record_hygiene_score}/100 · {loan.tier} tier",
                recommendation=(
                    "Re-scan the supplier bill to verify line math, clear this alert, and boost "
                    f"your collateral-free credit eligibility (currently {format_npr(loan.eligible_credit_npr)})."
                ),
                suggested_prompt="Check my loan readiness score",
            )
        )

    # 2. Low-stock SKUs with stockout %, reorder cost, and resale profit upside
    for card in low_stock_cards[:3]:
        inv_id = int(card.metrics.get("inventory_id") or 0)
        inv = inv_by_id.get(inv_id)
        qty = float(card.metrics.get("current_quantity") or 0.0)
        threshold = float(card.metrics.get("reorder_threshold") or 0.0)
        unit = str(card.metrics.get("unit") or "units")
        reorder_qty = float(card.metrics.get("recommended_reorder_quantity") or 0.0)
        est_cost = float(card.metrics.get("estimated_reorder_cost_npr") or 0.0)
        supplier = str(card.metrics.get("supplier_name") or "current supplier")
        item_name = str(card.metrics.get("item_name") or card.title.replace("Restock ", ""))

        pct_left = int(round((qty / threshold) * 100)) if threshold > 0 else 0
        priority: AnalystPriority = "critical" if (qty <= 0 or pct_left <= 35) else "high"

        resale_note = ""
        if inv is not None:
            sp = float(inv["selling_price"])
            uc = float(inv["unit_cost"])
            if sp > uc:
                expected_profit = round(reorder_qty * (sp - uc), 2)
                margin = _margin_pct(uc, sp)
                resale_note = (
                    f" Reselling this restock yields ~{format_npr(expected_profit)} gross profit ({margin:.0f}% margin)."
                )

        insights.append(
            AnalystInsight(
                priority=priority,
                category="restock",
                title=f"Restock {item_name}",
                detail=(
                    f"At {format_qty(qty)} {unit} ({pct_left}% of {format_qty(threshold)} {unit} safety stock). "
                    f"Primary supplier: {supplier}."
                ),
                impact_label=f"{format_npr(est_cost)} reorder cost",
                recommendation=(
                    f"Order {format_qty(reorder_qty)} {unit} now to avoid stockout.{resale_note}"
                ),
                suggested_prompt=f"Compare supplier prices for {item_name}",
            )
        )

    # 3. Udharo cash recovery -> link receivables directly to restock funding
    udharo_cards = [s for s in live_pulse.suggestions if s.category == "udharo_collection"]
    for card in udharo_cards[:2]:
        bal = float(card.metrics.get("udharo_balance_npr") or 0.0)
        cust_name = str(card.metrics.get("customer_name") or "Customer")
        oldest = str(card.metrics.get("oldest_udharo_at") or "")[:10]
        share = int(round((bal / total_udharo) * 100)) if total_udharo > 0 else 100
        funding_note = ""
        if total_reorder_cost > 0:
            cover_pct = min(100, int(round((bal / total_reorder_cost) * 100)))
            funding_note = f" Collecting this covers {cover_pct}% of your immediate restock bill."

        insights.append(
            AnalystInsight(
                priority="high" if (bal >= 5000 or card.priority == "high") else "medium",
                category="udharo",
                title=f"Collect Udharo: {cust_name}",
                detail=(
                    f"{format_npr(bal)} open ({share}% of receivables"
                    + (f", since {oldest}" if oldest else "")
                    + ")."
                ),
                impact_label=f"{format_npr(bal)} cash locked",
                recommendation=(
                    f"Send a quick WhatsApp reminder to {cust_name} today to turn credit into working cash.{funding_note}"
                ),
                suggested_prompt=f"Draft a WhatsApp Udharo reminder for {cust_name}",
            )
        )

    # 4. Top-mover & Margin growth opportunity
    top_movers = [s for s in live_pulse.suggestions if s.category == "top_mover"]
    if top_movers:
        mover = top_movers[0]
        m_name = str(mover.metrics.get("item_name") or "Top Seller")
        units_sold = float(mover.metrics.get("units_sold") or 0.0)
        rev = float(mover.metrics.get("revenue_npr") or 0.0)
        unit_label = str(mover.metrics.get("unit") or "units")
        inv_match = inv_by_lower.get(m_name.lower())
        margin_str = ""
        impact = f"{format_npr(rev)} revenue"
        if inv_match:
            m_pct = _margin_pct(float(inv_match["unit_cost"]), float(inv_match["selling_price"]))
            margin_str = f" at {m_pct:.0f}% gross margin"
            impact = f"{format_npr(rev)} sales · {m_pct:.0f}% margin"

        insights.append(
            AnalystInsight(
                priority="opportunity",
                category="growth",
                title=f"Protect Top Mover: {m_name}",
                detail=(
                    f"{format_qty(units_sold)} {unit_label} sold generating {format_npr(rev)}{margin_str}. "
                    f"Current stock: {format_qty(float(mover.metrics.get('current_quantity') or 0))} {unit_label}."
                ),
                impact_label=impact,
                recommendation=(
                    f"Negotiate a bulk supplier discount on {m_name} to expand profit per {unit_label} "
                    "while keeping buffer stock above 2 weeks of demand."
                ),
                suggested_prompt=f"Compare supplier prices for {m_name}",
            )
        )
    elif inv_rows:
        # Fallback margin opportunity from inventory catalog when no sales exist yet
        best_margin_row = max(
            inv_rows,
            key=lambda r: _margin_pct(float(r["unit_cost"]), float(r["selling_price"])),
        )
        bm_pct = _margin_pct(
            float(best_margin_row["unit_cost"]), float(best_margin_row["selling_price"])
        )
        insights.append(
            AnalystInsight(
                priority="opportunity",
                category="margin",
                title=f"Highest-Margin SKU: {best_margin_row['name']}",
                detail=(
                    f"Costs {format_npr(float(best_margin_row['unit_cost']))} and sells at "
                    f"{format_npr(float(best_margin_row['selling_price']))} ({bm_pct:.0f}% margin)."
                ),
                impact_label=f"{bm_pct:.0f}% gross margin",
                recommendation=(
                    f"Feature {best_margin_row['name']} with repeat buyers to lift overall shop profit."
                ),
                suggested_prompt="Give me the summary of the stock/inventory",
            )
        )

    # Synthesize crisp executive headline (bottom line up front!)
    headline_bits: list[str] = []
    if live_pulse.summary.unresolved_discrepancies_count > 0:
        headline_bits.append(
            f"{live_pulse.summary.unresolved_discrepancies_count} flagged bill discrepancy needs audit"
        )
    if low_count > 0:
        headline_bits.append(
            f"{low_count} low-stock item{'s' if low_count != 1 else ''} need ~{format_npr(total_reorder_cost)} to restock"
        )
    if total_udharo > 0:
        headline_bits.append(f"{format_npr(total_udharo)} in open Udharo can be collected for working cash")

    if headline_bits:
        headline = (
            "Top priority: "
            + ", and ".join(headline_bits)
            + f". Estimated profit stands at {format_npr(est_profit)} ({gross_margin_pct:.0f}% gross margin)."
        )
    else:
        headline = (
            f"Operations are healthy: zero low-stock alerts, zero open Udharo, "
            f"and {format_npr(est_profit)} estimated profit on {format_npr(net_sales)} net sales."
        )

    return AnalystBrief(
        kind="business_pulse",
        title="Executive Business Pulse",
        headline=headline,
        metrics=metrics,
        insights=insights,
    )


def build_inventory_brief(db_path: Path) -> AnalystBrief:
    """Build a deep inventory valuation, margin, and restock intelligence brief."""
    inv_space = get_inventory_space(db_path)
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, sku, name, category, quantity, unit, reorder_threshold,
                   unit_cost, selling_price, supplier_name
            FROM inventory
            ORDER BY quantity * unit_cost DESC, name ASC
            """
        ).fetchall()

    total_cost = round(sum(float(r["quantity"]) * float(r["unit_cost"]) for r in rows), 2)
    total_retail = round(sum(float(r["quantity"]) * float(r["selling_price"]) for r in rows), 2)
    embedded_profit = round(max(0.0, total_retail - total_cost), 2)
    avg_margin = round((embedded_profit / total_retail) * 100.0, 1) if total_retail > 0 else 0.0

    low_rows = [r for r in rows if float(r["quantity"]) <= float(r["reorder_threshold"])]
    total_reorder_cost = round(
        sum(
            _recommended_reorder_qty(float(r["quantity"]), float(r["reorder_threshold"]))
            * float(r["unit_cost"])
            for r in low_rows
        ),
        2,
    )

    best_margin_row = (
        max(rows, key=lambda r: _margin_pct(float(r["unit_cost"]), float(r["selling_price"])))
        if rows
        else None
    )
    top_capital_row = rows[0] if rows else None

    metrics = [
        AnalystMetric(
            label="Stock at Cost",
            value=format_npr(total_cost),
            subtext=f"{inv_space.summary.total_items} SKUs · {inv_space.summary.total_categories} categories",
            tone="neutral",
        ),
        AnalystMetric(
            label="Retail Potential",
            value=format_npr(total_retail),
            subtext=f"+{format_npr(embedded_profit)} profit ({avg_margin:.0f}% avg margin)",
            tone="positive" if embedded_profit > 0 else "neutral",
        ),
        AnalystMetric(
            label="Low-Stock Risk",
            value=f"{len(low_rows)} item{'s' if len(low_rows) != 1 else ''}",
            subtext=f"{format_npr(total_reorder_cost)} to restock" if low_rows else "All above safety stock",
            tone="danger" if len(low_rows) >= 2 else ("warning" if len(low_rows) == 1 else "positive"),
        ),
        AnalystMetric(
            label="Best Margin",
            value=(
                f"{_margin_pct(float(best_margin_row['unit_cost']), float(best_margin_row['selling_price'])):.0f}%"
                if best_margin_row
                else "0%"
            ),
            subtext=str(best_margin_row["name"]) if best_margin_row else "No stock",
            tone="positive",
        ),
    ]

    insights: list[AnalystInsight] = []

    for r in low_rows[:3]:
        qty = float(r["quantity"])
        threshold = float(r["reorder_threshold"])
        unit = str(r["unit"])
        reorder_qty = _recommended_reorder_qty(qty, threshold)
        est_cost = round(reorder_qty * float(r["unit_cost"]), 2)
        pct_left = int(round((qty / threshold) * 100)) if threshold > 0 else 0
        insights.append(
            AnalystInsight(
                priority="critical" if (qty <= 0 or pct_left <= 35) else "high",
                category="restock",
                title=f"Low Stock: {r['name']}",
                detail=(
                    f"{format_qty(qty)} {unit} left vs {format_qty(threshold)} {unit} threshold "
                    f"({pct_left}% remaining). Supplier: {r['supplier_name']}."
                ),
                impact_label=f"Order {format_qty(reorder_qty)} {unit} ({format_npr(est_cost)})",
                recommendation=(
                    f"Reorder {format_qty(reorder_qty)} {unit} from {r['supplier_name']} or compare "
                    "Nepal wholesale quotes before stock runs out."
                ),
                suggested_prompt=f"Compare supplier prices for {r['name']}",
            )
        )

    if top_capital_row is not None and total_cost > 0:
        cap_val = round(float(top_capital_row["quantity"]) * float(top_capital_row["unit_cost"]), 2)
        cap_share = int(round((cap_val / total_cost) * 100))
        insights.append(
            AnalystInsight(
                priority="medium",
                category="inventory",
                title=f"Largest Capital Concentration: {top_capital_row['name']}",
                detail=(
                    f"{format_qty(float(top_capital_row['quantity']))} {top_capital_row['unit']} on hand "
                    f"holding {format_npr(cap_val)} ({cap_share}% of your total stock capital)."
                ),
                impact_label=f"{cap_share}% of stock value",
                recommendation=(
                    f"Prioritize steady sell-through on {top_capital_row['name']} to keep working capital liquid."
                ),
                suggested_prompt="How is my profit and cash flow?",
            )
        )

    if best_margin_row is not None:
        bm_pct = _margin_pct(
            float(best_margin_row["unit_cost"]), float(best_margin_row["selling_price"])
        )
        unit_profit = round(
            float(best_margin_row["selling_price"]) - float(best_margin_row["unit_cost"]), 2
        )
        insights.append(
            AnalystInsight(
                priority="opportunity",
                category="margin",
                title=f"Profit Driver: {best_margin_row['name']}",
                detail=(
                    f"Earns {format_npr(unit_profit)} profit per {best_margin_row['unit']} "
                    f"(cost {format_npr(float(best_margin_row['unit_cost']))} -> "
                    f"sell {format_npr(float(best_margin_row['selling_price']))})."
                ),
                impact_label=f"{bm_pct:.0f}% gross margin",
                recommendation=(
                    f"Upsell {best_margin_row['name']} on regular customer orders to grow net profit faster."
                ),
                suggested_prompt=f"Analyze {best_margin_row['name']}",
            )
        )

    headline = (
        f"You hold {inv_space.summary.total_items} inventory items worth {format_npr(total_cost)} at cost "
        f"({format_npr(total_retail)} retail potential, +{format_npr(embedded_profit)} embedded profit). "
        + (
            f"{len(low_rows)} item{'s need' if len(low_rows) != 1 else ' needs'} immediate restocking (~{format_npr(total_reorder_cost)})."
            if low_rows
            else "All items are comfortably above reorder thresholds."
        )
    )

    return AnalystBrief(
        kind="inventory_summary",
        title="Inventory Intelligence Brief",
        headline=headline,
        metrics=metrics,
        insights=insights,
    )


def build_financial_brief(db_path: Path) -> AnalystBrief:
    """Build a structured P&L, COGS, cash flow, and receivables analyst brief."""
    kpis = _load_financial_kpis(db_path)
    loan = get_loan_readiness_report(db_path)

    net_sales = kpis["net_sales_npr"]
    cogs = kpis["cost_of_goods_sold_npr"]
    opex = kpis["operating_expenses_npr"]
    est_profit = kpis["estimated_profit_npr"]
    net_cash = kpis["net_cash_flow_npr"]
    gross_profit = round(net_sales - cogs, 2)
    gross_margin = round((gross_profit / net_sales) * 100.0, 1) if net_sales > 0 else 0.0
    net_margin = round((est_profit / net_sales) * 100.0, 1) if net_sales > 0 else 0.0

    metrics = [
        AnalystMetric(
            label="Net Sales",
            value=format_npr(net_sales),
            subtext=f"COGS {format_npr(cogs)}",
            tone="positive" if net_sales > 0 else "neutral",
        ),
        AnalystMetric(
            label="Est. Profit",
            value=format_npr(est_profit),
            subtext=f"{net_margin:.0f}% net · {gross_margin:.0f}% gross",
            tone="positive" if est_profit > 0 else ("danger" if est_profit < 0 else "neutral"),
        ),
        AnalystMetric(
            label="Net Cash Flow",
            value=format_npr(net_cash),
            subtext=f"OpEx {format_npr(opex)}",
            tone="positive" if net_cash >= 0 else "warning",
        ),
        AnalystMetric(
            label="Receivables",
            value=format_npr(loan.total_udharo_receivable),
            subtext=f"{loan.tier} loan tier",
            tone="warning" if loan.total_udharo_receivable > 0 else "positive",
        ),
    ]

    insights: list[AnalystInsight] = [
        AnalystInsight(
            priority="opportunity" if est_profit > 0 else "high",
            category="margin",
            title="Gross & Net Profitability",
            detail=(
                f"Sales of {format_npr(net_sales)} minus {format_npr(cogs)} COGS leave "
                f"{format_npr(gross_profit)} gross profit ({gross_margin:.0f}% margin); "
                f"after {format_npr(opex)} expenses, estimated profit is {format_npr(est_profit)}."
            ),
            impact_label=f"{gross_margin:.0f}% gross margin",
            recommendation=(
                "Protect margin by auditing supplier purchase bills and pushing your highest-margin SKUs."
            ),
            suggested_prompt="Give me the summary of the stock/inventory",
        ),
        AnalystInsight(
            priority="high" if net_cash < 0 else "opportunity",
            category="cashflow",
            title="Cash Flow vs Profit Position",
            detail=(
                f"Real cash movement (cash collected minus purchases & expenses) is {format_npr(net_cash)}."
                + (
                    f" You also have {format_npr(loan.total_udharo_receivable)} sitting in customer Udharo."
                    if loan.total_udharo_receivable > 0
                    else " Zero cash is trapped in unpaid Udharo."
                )
            ),
            impact_label=f"{format_npr(net_cash)} net cash",
            recommendation=(
                "Collect open Udharo balances to convert paper profit into cash on hand."
                if loan.total_udharo_receivable > 0
                else "Cash discipline is strong — keep recording sales as Paid by default."
            ),
            suggested_prompt="Check my loan readiness",
        ),
    ]

    headline = (
        f"Net sales are {format_npr(net_sales)} with {format_npr(est_profit)} estimated profit "
        f"({gross_margin:.0f}% gross margin) and {format_npr(net_cash)} net cash flow."
    )

    return AnalystBrief(
        kind="financial_summary",
        title="Financial & Profit Brief",
        headline=headline,
        metrics=metrics,
        insights=insights,
    )


def build_loan_readiness_brief(db_path: Path) -> AnalystBrief:
    """Build a structured Loan-Readiness & Record Hygiene analyst brief."""
    report = get_loan_readiness_report(db_path)

    metrics = [
        AnalystMetric(
            label="Loan Tier",
            value=report.tier,
            subtext=f"Hygiene {report.record_hygiene_score}/100",
            tone="positive" if report.tier == "Gold" else ("warning" if report.tier == "Silver" else "danger"),
        ),
        AnalystMetric(
            label="Eligible Credit",
            value=format_npr(report.eligible_credit_npr),
            subtext="Collateral-free estimate",
            tone="positive" if report.eligible_credit_npr > 0 else "neutral",
        ),
        AnalystMetric(
            label="Stock Assets",
            value=format_npr(report.inventory_asset_value),
            subtext=f"Surplus {format_npr(report.net_profit)}",
            tone="neutral",
        ),
        AnalystMetric(
            label="Open Udharo",
            value=format_npr(report.total_udharo_receivable),
            subtext=f"{report.unresolved_discrepancy_alerts} bill alert{'s' if report.unresolved_discrepancy_alerts != 1 else ''}",
            tone="warning" if (report.total_udharo_receivable > 0 or report.unresolved_discrepancy_alerts > 0) else "positive",
        ),
    ]

    insights: list[AnalystInsight] = []
    for idx, action in enumerate(report.improvement_actions[:3]):
        impact_txt = (
            f"+{format_npr(float(action.estimated_credit_unlock_npr))} credit unlock"
            if action.estimated_credit_unlock_npr > 0
            else "Hygiene boost"
        )
        insights.append(
            AnalystInsight(
                priority="high" if idx == 0 else "medium",
                category="hygiene",
                title=action.title,
                detail=action.description,
                impact_label=impact_txt,
                recommendation="Complete this step to raise your hygiene score and unlock higher credit.",
                suggested_prompt=action.suggested_prompt or "How is my profit and cash flow?",
            )
        )

    headline = (
        f"Your factory qualifies for {report.tier} tier ({report.record_hygiene_score}/100 Record Hygiene) "
        f"with an estimated {format_npr(report.eligible_credit_npr)} collateral-free credit line."
    )

    return AnalystBrief(
        kind="loan_readiness",
        title="Loan-Readiness Brief",
        headline=headline,
        metrics=metrics,
        insights=insights,
    )


def build_supplier_brief(research: SupplierResearchResponse) -> AnalystBrief:
    """Build a structured Nepal supplier comparison brief."""
    best = research.best_option if research.suppliers else None
    item_label = (
        research.matched_inventory_item.name
        if research.matched_inventory_item is not None
        else research.query
    )
    metrics = [
        AnalystMetric(
            label="Item",
            value=item_label,
            subtext=f"Qty: {format_qty(research.recommended_reorder_quantity)} {research.unit}",
            tone="neutral",
        ),
        AnalystMetric(
            label="Best Quote",
            value=f"{format_npr(best.unit_price_npr)}/{research.unit}" if best else "N/A",
            subtext=best.supplier_name if best else "No match",
            tone="positive",
        ),
        AnalystMetric(
            label="Est. Order Total",
            value=format_npr(research.estimated_best_total_npr),
            subtext=best.city if best else "",
            tone="neutral",
        ),
        AnalystMetric(
            label="Savings Potential",
            value=format_npr(research.potential_savings_npr)
            if research.potential_savings_npr > 0
            else "Best rate",
            subtext="vs current unit cost",
            tone="positive" if research.potential_savings_npr > 0 else "neutral",
        ),
    ]

    insights: list[AnalystInsight] = []
    for idx, quote in enumerate(research.suppliers[:3]):
        savings_label = (
            f"Saves {format_npr(quote.savings_vs_current_npr)}"
            if quote.savings_vs_current_npr and quote.savings_vs_current_npr > 0
            else f"{format_npr(quote.estimated_total_npr)} total"
        )
        insights.append(
            AnalystInsight(
                priority="opportunity" if idx == 0 else "medium",
                category="supplier",
                title=f"{quote.supplier_name} ({quote.city})",
                detail=(
                    f"{format_npr(quote.unit_price_npr)}/{research.unit} · MOQ {format_qty(quote.min_order_qty)} "
                    f"{research.unit} · Lead time {quote.lead_time_days} day(s)."
                ),
                impact_label=savings_label,
                recommendation=(
                    f"Order {format_qty(research.recommended_reorder_quantity)} {research.unit} "
                    f"(est. {format_npr(quote.estimated_total_npr)}) via {quote.contact}."
                ),
                suggested_prompt=f"Add {int(research.recommended_reorder_quantity)} {item_label} to stock",
            )
        )

    return AnalystBrief(
        kind="supplier_research",
        title=f"Supplier Quote Analysis: {item_label}",
        headline=research.recommended_action,
        metrics=metrics,
        insights=insights,
    )


def build_alerts_brief(alerts: list[AlertResponse]) -> AnalystBrief:
    """Build a structured active-alerts brief."""
    high_cnt = sum(1 for a in alerts if a.severity == "critical")
    metrics = [
        AnalystMetric(
            label="Active Alerts",
            value=str(len(alerts)),
            subtext=f"{high_cnt} critical" if high_cnt else "Needs attention",
            tone="danger" if high_cnt else ("warning" if alerts else "positive"),
        ),
        AnalystMetric(
            label="Low Stock",
            value=str(sum(1 for a in alerts if a.alert_type == "low_stock")),
            subtext="Below threshold",
            tone="warning",
        ),
        AnalystMetric(
            label="Bill Issues",
            value=str(sum(1 for a in alerts if a.alert_type == "bill_discrepancy")),
            subtext="Audit discrepancies",
            tone="danger" if any(a.alert_type == "bill_discrepancy" for a in alerts) else "positive",
        ),
        AnalystMetric(
            label="Overdue Udharo",
            value=str(sum(1 for a in alerts if a.alert_type == "udharo_overdue")),
            subtext="Collection follow-ups",
            tone="warning" if any(a.alert_type == "udharo_overdue" for a in alerts) else "positive",
        ),
    ]

    insights: list[AnalystInsight] = []
    for alert in alerts[:4]:
        if alert.alert_type == "low_stock":
            prompt = "Give me the summary of the stock/inventory"
            cat = "restock"
            rec = "Compare supplier quotes and restock before hitting zero."
        elif alert.alert_type == "udharo_overdue":
            prompt = "How is my profit and cash flow?"
            cat = "udharo"
            rec = "Send a polite WhatsApp reminder to collect the open balance."
        else:
            prompt = "Check my loan readiness score"
            cat = "hygiene"
            rec = "Re-scan and confirm the corrected supplier bill to clear this discrepancy."

        insights.append(
            AnalystInsight(
                priority="critical" if alert.severity == "critical" else "high",
                category=cat,  # type: ignore[arg-type]
                title=alert.alert_type.replace("_", " ").title(),
                detail=alert.message,
                impact_label=alert.severity.upper(),
                recommendation=rec,
                suggested_prompt=prompt,
            )
        )

    headline = (
        f"You have {len(alerts)} active alerts requiring attention."
        if alerts
        else "All clear — zero active operational alerts."
    )

    return AnalystBrief(
        kind="alerts_summary",
        title="Operational Alerts Brief",
        headline=headline,
        metrics=metrics,
        insights=insights,
    )


def build_product_brief(db_path: Path, item_id: int) -> AnalystBrief:
    """Build a proactive, number-backed Product Intelligence Brief for a single Inventory Item."""
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, sku, name, category, quantity, unit, reorder_threshold,
                   unit_cost, selling_price, supplier_name
            FROM inventory
            WHERE id = ?
            """,
            (item_id,),
        ).fetchone()
        all_rows = conn.execute(
            "SELECT unit_cost, selling_price FROM inventory WHERE selling_price > 0"
        ).fetchall()
        sale_rows = conn.execute(
            "SELECT items_json, total_amount FROM transactions WHERE type = 'sale'"
        ).fetchall()

    assert row is not None
    name = str(row["name"])
    unit = str(row["unit"])
    qty = float(row["quantity"])
    threshold = float(row["reorder_threshold"])
    unit_cost = float(row["unit_cost"])
    selling_price = float(row["selling_price"])
    supplier = str(row["supplier_name"])

    margin = _margin_pct(unit_cost, selling_price)
    unit_profit = round(max(0.0, selling_price - unit_cost), 2)
    stock_cost_val = round(qty * unit_cost, 2)
    stock_retail_val = round(qty * selling_price, 2)
    embedded_profit = round(max(0.0, stock_retail_val - stock_cost_val), 2)
    pct_of_threshold = int(round((qty / threshold) * 100)) if threshold > 0 else 100
    is_low = qty <= threshold

    avg_shop_margin = (
        round(
            sum(_margin_pct(float(r["unit_cost"]), float(r["selling_price"])) for r in all_rows)
            / len(all_rows),
            1,
        )
        if all_rows
        else margin
    )

    units_sold = 0.0
    revenue_generated = 0.0
    order_count = 0
    for s in sale_rows:
        try:
            entries = json.loads(str(s["items_json"]))
        except json.JSONDecodeError:
            continue
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if str(entry.get("name", "")).strip().lower() == name.lower():
                l_qty = float(entry.get("quantity") or 0.0)
                l_tot = float(entry.get("total") or 0.0)
                if l_tot <= 0 and l_qty > 0:
                    l_tot = round(l_qty * float(entry.get("unit_price") or selling_price), 2)
                units_sold = round(units_sold + l_qty, 2)
                revenue_generated = round(revenue_generated + l_tot, 2)
                order_count += 1

    metrics = [
        AnalystMetric(
            label="In Stock",
            value=f"{format_qty(qty)} {unit}",
            subtext=(
                f"{pct_of_threshold}% of {format_qty(threshold)} {unit} safety stock"
                if threshold > 0
                else "No threshold set"
            ),
            tone="danger" if (qty <= 0 or (is_low and pct_of_threshold <= 35)) else ("warning" if is_low else "positive"),
        ),
        AnalystMetric(
            label="Unit Margin",
            value=f"{margin:.0f}%",
            subtext=f"Sell {format_npr(selling_price)} · Cost {format_npr(unit_cost)}",
            tone="positive" if margin >= avg_shop_margin else "neutral",
        ),
        AnalystMetric(
            label="Sales Recorded",
            value=format_npr(revenue_generated),
            subtext=f"{format_qty(units_sold)} {unit} across {order_count} order{'s' if order_count != 1 else ''}",
            tone="positive" if revenue_generated > 0 else "neutral",
        ),
        AnalystMetric(
            label="Stock Value",
            value=format_npr(stock_cost_val),
            subtext=f"{format_npr(stock_retail_val)} retail (+{format_npr(embedded_profit)})",
            tone="neutral",
        ),
    ]

    insights: list[AnalystInsight] = []

    if is_low:
        reorder_qty = _recommended_reorder_qty(qty, threshold)
        est_cost = round(reorder_qty * unit_cost, 2)
        resale_profit = round(reorder_qty * unit_profit, 2)
        insights.append(
            AnalystInsight(
                priority="critical" if (qty <= 0 or pct_of_threshold <= 35) else "high",
                category="restock",
                title=f"Immediate Restock Needed: {name}",
                detail=(
                    f"Only {format_qty(qty)} {unit} left vs {format_qty(threshold)} {unit} safety threshold. "
                    f"Current supplier: {supplier}."
                ),
                impact_label=f"{format_npr(est_cost)} reorder cost",
                recommendation=(
                    f"Reorder {format_qty(reorder_qty)} {unit} now (~{format_npr(est_cost)}). "
                    f"Selling that batch adds ~{format_npr(resale_profit)} gross profit."
                ),
                suggested_prompt=f"Compare supplier prices for {name}",
            )
        )
    else:
        insights.append(
            AnalystInsight(
                priority="opportunity",
                category="inventory",
                title=f"Healthy Stock Buffer: {name}",
                detail=(
                    f"{format_qty(qty)} {unit} on hand ({pct_of_threshold}% of {format_qty(threshold)} {unit} threshold), "
                    f"holding {format_npr(stock_cost_val)} in working capital."
                ),
                impact_label=f"+{format_npr(embedded_profit)} retail upside",
                recommendation=(
                    f"No urgent reorder required — focus on selling current stock to unlock {format_npr(stock_retail_val)} cash."
                ),
                suggested_prompt=f"Compare supplier prices for {name}",
            )
        )

    margin_delta = round(margin - avg_shop_margin, 1)
    if margin_delta >= 2.0:
        margin_rec = (
            f"Beats your shop average margin ({avg_shop_margin:.0f}%) by +{margin_delta:.0f} pts — "
            f"feature {name} with repeat buyers to lift overall profit."
        )
        m_priority: AnalystPriority = "opportunity"
    elif margin_delta <= -2.0:
        margin_rec = (
            f"Trails your shop average margin ({avg_shop_margin:.0f}%) by {abs(margin_delta):.0f} pts — "
            f"check alternative Nepal wholesale quotes to lower unit cost from {format_npr(unit_cost)}."
        )
        m_priority = "medium"
    else:
        margin_rec = (
            f"Right in line with your {avg_shop_margin:.0f}% shop average margin — "
            f"earns {format_npr(unit_profit)} profit per {unit}."
        )
        m_priority = "opportunity"

    insights.append(
        AnalystInsight(
            priority=m_priority,
            category="margin",
            title=f"Pricing & Margin Analysis ({margin:.0f}%)",
            detail=(
                f"Unit cost {format_npr(unit_cost)} vs selling price {format_npr(selling_price)} "
                f"yields {format_npr(unit_profit)} gross profit per {unit}."
            ),
            impact_label=f"{format_npr(unit_profit)} profit/{unit}",
            recommendation=margin_rec,
            suggested_prompt="How is my profit and cash flow?",
        )
    )

    status_clause = (
        f"It is currently LOW on stock ({pct_of_threshold}% of safety threshold) — restock recommended."
        if is_low
        else f"Stock is healthy ({pct_of_threshold}% of threshold) with {format_npr(embedded_profit)} embedded retail profit."
    )
    headline = (
        f"{name}: {format_qty(qty)} {unit} in stock at {format_npr(selling_price)}/{unit} "
        f"({margin:.0f}% gross margin). {status_clause}"
    )

    return AnalystBrief(
        kind="product_summary",
        title=f"Product Intelligence: {name}",
        headline=headline,
        metrics=metrics,
        insights=insights,
    )

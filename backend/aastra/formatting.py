"""Formatting helpers for natural NPR spoken output and clean text."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

_MARKDOWN_LINK_PATTERN = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MARKDOWN_PATTERN = re.compile(r"[`*_#~]+")


def format_npr(amount: float) -> str:
    """Format an NPR amount with Rs. prefix without truncating fractional paisa."""
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        return f"Rs. {int(rounded):,}"
    return f"Rs. {rounded:,.2f}"


def format_npr_spoken(amount: float) -> str:
    """Format an NPR monetary value naturally for browser speech synthesis."""
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        return f"{int(rounded):,} rupees"
    return f"{rounded:,.2f} rupees"


def format_qty(quantity: float) -> str:
    """Format a quantity cleanly without trailing .0 or scientific notation."""
    rounded = round(float(quantity), 2)
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def sanitize_tts(text: str) -> str:
    """Strip markdown syntax and collapse whitespace for clean spoken output."""
    cleaned = _MARKDOWN_LINK_PATTERN.sub(r"\1", text)
    cleaned = _MARKDOWN_PATTERN.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def business_date() -> str:
    """Nepal trading day. Audit timestamps remain UTC."""
    return datetime.now(ZoneInfo("Asia/Kathmandu")).date().isoformat()


def line_total(quantity: float, price: float) -> float:
    """Round once to the nearest paisa after multiplying decimal inputs."""
    return float(
        (Decimal(str(quantity)) * Decimal(str(price))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    )

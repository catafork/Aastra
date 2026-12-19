"""Active Alerts service for low-stock, bill discrepancy, and Udharo alerts."""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from aastra.db import db_session
from aastra.formatting import format_qty
from aastra.schemas import (
    AlertResponse,
    AlertSeverity,
    AlertsResponse,
    AlertsSummary,
    AlertType,
    HudState,
)


def sync_operational_alerts(conn: sqlite3.Connection) -> None:
    """Refresh low-stock and resolved Udharo alerts inside an active SQLite transaction."""
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    low_rows = conn.execute(
        """
        SELECT name, quantity, unit, reorder_threshold
        FROM inventory
        WHERE quantity <= reorder_threshold
        ORDER BY name ASC
        """
    ).fetchall()
    desired_low_alerts: dict[str, AlertSeverity] = {}
    for row in low_rows:
        qty = float(row["quantity"])
        threshold = float(row["reorder_threshold"])
        severity: AlertSeverity = "critical" if qty < threshold else "warning"
        message = (
            f"Low stock: {row['name']} has {format_qty(qty)} {row['unit']} remaining "
            f"(reorder threshold: {format_qty(threshold)} {row['unit']})."
        )
        desired_low_alerts[message] = severity

    existing_rows = conn.execute(
        "SELECT id, severity, message FROM alerts WHERE alert_type = 'low_stock' AND is_resolved = 0"
    ).fetchall()
    existing_by_message: dict[str, tuple[int, str]] = {
        str(r["message"]): (int(r["id"]), str(r["severity"])) for r in existing_rows
    }

    # Resolve low_stock alerts that are no longer accurate.
    for msg, (alert_id, sev) in existing_by_message.items():
        if msg not in desired_low_alerts or desired_low_alerts[msg] != sev:
            conn.execute("UPDATE alerts SET is_resolved = 1 WHERE id = ?", (alert_id,))

    # Insert only newly triggered or changed low_stock alerts (preserving existing IDs/timestamps).
    for msg, sev in desired_low_alerts.items():
        existing = existing_by_message.get(msg)
        if existing is None or existing[1] != sev:
            conn.execute(
                """
                INSERT INTO alerts (severity, alert_type, message, is_resolved, created_at)
                VALUES (?, 'low_stock', ?, 0, ?)
                """,
                (sev, msg, now_iso),
            )

    # Resolve any udharo_overdue alert for customers whose Udharo balance is now 0.
    settled_customers = conn.execute(
        "SELECT name FROM customers WHERE udharo_balance <= 0"
    ).fetchall()
    for customer in settled_customers:
        escaped_name = (
            str(customer["name"])
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        conn.execute(
            """
            UPDATE alerts
            SET is_resolved = 1
            WHERE alert_type = 'udharo_overdue'
              AND is_resolved = 0
              AND message LIKE ? ESCAPE '\\'
            """,
            (f"Unpaid Udharo balance: {escaped_name} owes %",),
        )


def get_active_alerts(db_path: Path) -> AlertsResponse:
    """Return all unresolved operational Alerts sorted by severity and recency."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, severity, alert_type, message, is_resolved, created_at
            FROM alerts
            WHERE is_resolved = 0
            ORDER BY
                CASE severity
                    WHEN 'critical' THEN 0
                    WHEN 'warning' THEN 1
                    ELSE 2
                END ASC,
                created_at DESC,
                id ASC
            """
        ).fetchall()

    alerts = [
        AlertResponse(
            id=int(row["id"]),
            severity=cast(AlertSeverity, str(row["severity"])),
            alert_type=cast(AlertType, str(row["alert_type"])),
            message=str(row["message"]),
            is_resolved=bool(row["is_resolved"]),
            created_at=str(row["created_at"]),
        )
        for row in rows
    ]

    severity_counts = Counter(alert.severity for alert in alerts)
    type_counts: dict[AlertType, int] = dict(Counter(alert.alert_type for alert in alerts))
    total_active = len(alerts)
    critical_count = severity_counts["critical"]
    warning_count = severity_counts["warning"]
    info_count = severity_counts["info"]

    hud_state: HudState = "alert" if total_active > 0 else "idle"
    if total_active == 0:
        tts_text = "All clear. There are no active factory alerts right now."
    else:
        tts_text = (
            f"You have {total_active} active alerts, including {critical_count} critical "
            f"and {warning_count} warnings."
        )

    return AlertsResponse(
        summary=AlertsSummary(
            total_active=total_active,
            critical_count=critical_count,
            warning_count=warning_count,
            info_count=info_count,
            by_type=type_counts,
        ),
        alerts=alerts,
        hud_state=hud_state,
        tts_text=tts_text,
    )

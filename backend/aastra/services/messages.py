"""Messages Outbox service for WhatsApp, Email, and local messages."""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, cast

from aastra.db import db_session
from aastra.schemas import (
    HudState,
    MessageChannel,
    MessageResponse,
    MessagesOutboxResponse,
    MessagesOutboxSummary,
    MessageStatus,
)


class OutboxChannelAdapter(Protocol):
    """Adapter interface for delivering confirmed messages (ready for SMTP/WhatsApp wiring)."""

    channel: MessageChannel

    def deliver(
        self,
        conn: sqlite3.Connection,
        *,
        recipient_name: str,
        recipient_contact: str,
        subject: str,
        body: str,
    ) -> int: ...


class _SqliteOutboxAdapter:
    """Built-in SQLite Outbox adapter persisting confirmed messages with status='sent'."""

    def __init__(self, channel: MessageChannel) -> None:
        self.channel: MessageChannel = channel

    def deliver(
        self,
        conn: sqlite3.Connection,
        *,
        recipient_name: str,
        recipient_contact: str,
        subject: str,
        body: str,
    ) -> int:
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        cursor = conn.execute(
            """
            INSERT INTO messages (
                channel, recipient_name, recipient_contact, subject, body,
                status, created_at, sent_at
            ) VALUES (?, ?, ?, ?, ?, 'sent', ?, ?)
            """,
            (self.channel, recipient_name, recipient_contact, subject, body, now_iso, now_iso),
        )
        assert cursor.lastrowid is not None
        return int(cursor.lastrowid)


OUTBOX_ADAPTERS: dict[MessageChannel, OutboxChannelAdapter] = {
    "whatsapp": _SqliteOutboxAdapter("whatsapp"),
    "email": _SqliteOutboxAdapter("email"),
    "local": _SqliteOutboxAdapter("local"),
}


def send_message_in_tx(
    conn: sqlite3.Connection,
    *,
    channel: MessageChannel,
    recipient_name: str,
    recipient_contact: str,
    subject: str,
    body: str,
) -> int:
    """Deliver a confirmed message through its channel adapter inside an open transaction."""
    adapter = OUTBOX_ADAPTERS[channel]
    return adapter.deliver(
        conn,
        recipient_name=recipient_name,
        recipient_contact=recipient_contact,
        subject=subject,
        body=body,
    )


def get_messages_outbox(db_path: Path) -> MessagesOutboxResponse:
    """Return all drafted and sent Outbox messages with channel summary counts."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                id, channel, recipient_name, recipient_contact, subject,
                body, status, created_at, sent_at
            FROM messages
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()

    messages = [
        MessageResponse(
            id=int(row["id"]),
            channel=cast(MessageChannel, str(row["channel"])),
            recipient_name=str(row["recipient_name"]),
            recipient_contact=str(row["recipient_contact"]),
            subject=str(row["subject"]),
            body=str(row["body"]),
            status=cast(MessageStatus, str(row["status"])),
            created_at=str(row["created_at"]),
            sent_at=str(row["sent_at"]) if row["sent_at"] is not None else None,
        )
        for row in rows
    ]

    total = len(messages)
    sent_count = sum(1 for msg in messages if msg.status == "sent")
    drafted_count = sum(1 for msg in messages if msg.status == "drafted")
    by_channel: dict[MessageChannel, int] = dict(Counter(msg.channel for msg in messages))

    hud_state: HudState = "idle"
    if total == 0:
        tts_text = "Your messages outbox is currently empty."
    else:
        tts_text = (
            f"Your outbox has {total} message{'s' if total != 1 else ''}, "
            f"with {sent_count} sent."
        )

    return MessagesOutboxResponse(
        summary=MessagesOutboxSummary(
            total_messages=total,
            sent_count=sent_count,
            drafted_count=drafted_count,
            by_channel=by_channel,
        ),
        messages=messages,
        hud_state=hud_state,
        tts_text=tts_text,
    )

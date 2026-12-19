"""SQLite connection management and schema initialization."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    reorder_threshold REAL NOT NULL,
    unit_cost REAL NOT NULL,
    selling_price REAL NOT NULL,
    supplier_name TEXT NOT NULL,
    supplier_contact TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_name_ci
    ON inventory (LOWER(TRIM(name)));

CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_sku_ci
    ON inventory (LOWER(TRIM(sku)));

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL,
    udharo_balance REAL NOT NULL DEFAULT 0.0,
    total_purchases REAL NOT NULL DEFAULT 0.0,
    total_paid REAL NOT NULL DEFAULT 0.0,
    notes TEXT NOT NULL DEFAULT '',
    party_type TEXT NOT NULL DEFAULT 'customer' CHECK (party_type IN ('customer', 'retailer')),
    is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL CHECK (type IN ('sale', 'purchase', 'expense', 'customer_payment')),
    vendor_or_customer TEXT NOT NULL,
    customer_id INTEGER REFERENCES customers(id),
    payment_status TEXT NOT NULL CHECK (payment_status IN ('paid', 'udharo', 'partial')),
    paid_amount REAL NOT NULL DEFAULT 0.0,
    udharo_amount REAL NOT NULL DEFAULT 0.0,
    items_json TEXT NOT NULL DEFAULT '[]',
    subtotal REAL NOT NULL DEFAULT 0.0,
    tax REAL NOT NULL DEFAULT 0.0,
    total_amount REAL NOT NULL DEFAULT 0.0,
    cost_of_goods_sold REAL NOT NULL DEFAULT 0.0,
    bill_number TEXT,
    bill_date TEXT,
    bill_image_path TEXT,
    audit_status TEXT NOT NULL CHECK (audit_status IN ('verified', 'flagged', 'corrected')),
    audit_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    transaction_id INTEGER REFERENCES transactions(id),
    entry_type TEXT NOT NULL CHECK (
        entry_type IN ('sale_paid', 'sale_udharo', 'sale_partial', 'payment')
    ),
    items_json TEXT NOT NULL DEFAULT '[]',
    total_amount REAL NOT NULL DEFAULT 0.0,
    paid_amount REAL NOT NULL DEFAULT 0.0,
    udharo_delta REAL NOT NULL DEFAULT 0.0,
    balance_after REAL NOT NULL DEFAULT 0.0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL CHECK (channel IN ('whatsapp', 'email', 'local')),
    recipient_name TEXT NOT NULL,
    recipient_contact TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('drafted', 'sent', 'failed')),
    created_at TEXT NOT NULL,
    sent_at TEXT
);

CREATE TABLE IF NOT EXISTS pending_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action_type TEXT NOT NULL CHECK (
        action_type IN (
            'update_stock',
            'log_sale',
            'record_payment',
            'send_message',
            'record_bill'
        )
    ),
    summary_text TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    diff_preview_json TEXT NOT NULL,
    undo_meta_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'cancelled', 'undone')),
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    severity TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
    alert_type TEXT NOT NULL CHECK (
        alert_type IN ('low_stock', 'bill_discrepancy', 'udharo_overdue', 'cashflow')
    ),
    message TEXT NOT NULL,
    is_resolved INTEGER NOT NULL DEFAULT 0 CHECK (is_resolved IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT NOT NULL,
    summary TEXT NOT NULL,
    sources_json TEXT NOT NULL DEFAULT '[]',
    recommended_action TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
"""


def get_connection(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite connection configured with row access and foreign keys."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a SQLite connection that commits or rolls back."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    """Create all AASTRA SQLite tables if they do not yet exist."""
    conn.executescript(SCHEMA_SQL)
    conn.execute("PRAGMA foreign_keys = ON;")
    _add_missing_customer_columns(conn)
    _add_missing_transaction_columns(conn)
    _migrate_pending_actions_table(conn)


def _add_missing_transaction_columns(conn: sqlite3.Connection) -> None:
    """Additively migrate transactions table for COGS tracking."""
    existing = {str(row[1]) for row in conn.execute("PRAGMA table_info(transactions)")}
    if "cost_of_goods_sold" not in existing:
        conn.execute(
            "ALTER TABLE transactions ADD COLUMN cost_of_goods_sold REAL NOT NULL DEFAULT 0.0"
        )


def _migrate_pending_actions_table(conn: sqlite3.Connection) -> None:
    """Add undo_meta_json and allow 'undone' status on existing pending_actions tables."""
    existing_cols = {str(row[1]) for row in conn.execute("PRAGMA table_info(pending_actions)")}
    table_sql_row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='pending_actions'"
    ).fetchone()
    table_sql = str(table_sql_row[0]) if table_sql_row else ""
    if "undo_meta_json" in existing_cols and "'undone'" in table_sql:
        return
    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS pending_actions_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_type TEXT NOT NULL CHECK (
                action_type IN (
                    'update_stock',
                    'log_sale',
                    'record_payment',
                    'send_message',
                    'record_bill'
                )
            ),
            summary_text TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            diff_preview_json TEXT NOT NULL,
            undo_meta_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'cancelled', 'undone')),
            created_at TEXT NOT NULL,
            resolved_at TEXT
        );
        INSERT INTO pending_actions_new (
            id, action_type, summary_text, payload_json, diff_preview_json,
            undo_meta_json, status, created_at, resolved_at
        )
        SELECT
            id, action_type, summary_text, payload_json, diff_preview_json,
            '{}', status, created_at, resolved_at
        FROM pending_actions;
        DROP TABLE pending_actions;
        ALTER TABLE pending_actions_new RENAME TO pending_actions;
        """
    )
    conn.execute("PRAGMA foreign_keys = ON;")


def _add_missing_customer_columns(conn: sqlite3.Connection) -> None:
    """Additively migrate databases created before party type and favourites existed."""
    existing = {str(row[1]) for row in conn.execute("PRAGMA table_info(customers)")}
    if "party_type" not in existing:
        conn.execute(
            "ALTER TABLE customers ADD COLUMN party_type TEXT NOT NULL DEFAULT 'customer' "
            "CHECK (party_type IN ('customer', 'retailer'))"
        )
    if "is_favorite" not in existing:
        conn.execute(
            "ALTER TABLE customers ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0 "
            "CHECK (is_favorite IN (0, 1))"
        )
    if "email" not in existing:
        conn.execute("ALTER TABLE customers ADD COLUMN email TEXT NOT NULL DEFAULT ''")


def check_database_health(db_path: Path) -> bool:
    """Return True if the SQLite database responds to a simple read probe."""
    try:
        with db_session(db_path) as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row and row["ok"] == 1)
    except sqlite3.Error:
        return False

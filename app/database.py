"""Lapisan SQLite: skema, koneksi, dan fungsi akses data.

Tabel:
  - messages              : log semua pesan masuk/keluar (untuk review & debug)
  - orders                : pesanan yang terdeteksi dari chat customer
  - faq_chunks            : cache knowledge base FAQ klien (dimuat dari JSON)
  - conversation_status   : status percakapan per nomor (auto / paused_for_human)

Sengaja memakai sqlite3 standar library tanpa ORM agar template ringan
dan mudah dipahami klien/teknisi yang akan deploy.
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import config


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection():
    """Context manager koneksi SQLite dengan row_factory dict-like."""
    # check_same_thread=False agar aman dipakai dari worker Flask/gunicorn.
    conn = sqlite3.connect(config.DATABASE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Buat folder DB & semua tabel jika belum ada. Idempotent."""
    os.makedirs(os.path.dirname(config.DATABASE_PATH) or ".", exist_ok=True)
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                wa_id           TEXT NOT NULL,
                direction       TEXT NOT NULL CHECK (direction IN ('in', 'out')),
                message_type    TEXT DEFAULT 'text',
                body            TEXT,
                wa_message_id   TEXT,
                created_at      TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_wa_id ON messages(wa_id);

            CREATE TABLE IF NOT EXISTS orders (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                wa_id           TEXT NOT NULL,
                customer_name   TEXT,
                product         TEXT,
                quantity        TEXT,
                notes           TEXT,
                raw_message     TEXT,
                status          TEXT NOT NULL DEFAULT 'pending',
                created_at      TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_orders_wa_id ON orders(wa_id);

            CREATE TABLE IF NOT EXISTS faq_chunks (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                question        TEXT NOT NULL,
                answer          TEXT NOT NULL,
                category        TEXT
            );

            CREATE TABLE IF NOT EXISTS conversation_status (
                wa_id           TEXT PRIMARY KEY,
                status          TEXT NOT NULL DEFAULT 'auto'
                                CHECK (status IN ('auto', 'paused_for_human')),
                paused_until    TEXT,
                updated_at      TEXT NOT NULL
            );
            """
        )


# ----------------------------- messages --------------------------------- #
def log_message(
    wa_id: str,
    direction: str,
    body: str,
    message_type: str = "text",
    wa_message_id: str | None = None,
) -> None:
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO messages (wa_id, direction, message_type, body, wa_message_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (wa_id, direction, message_type, body, wa_message_id, _utcnow()),
        )


def get_recent_messages(wa_id: str, limit: int = 5) -> list[dict]:
    """Ambil `limit` pesan terakhir untuk satu nomor, urut kronologis (lama->baru)."""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT direction, body, created_at FROM messages
               WHERE wa_id = ? ORDER BY id DESC LIMIT ?""",
            (wa_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def is_duplicate_message(wa_message_id: str) -> bool:
    """Cek apakah message_id WhatsApp sudah pernah diproses (anti double-handle)."""
    if not wa_message_id:
        return False
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM messages WHERE wa_message_id = ? AND direction = 'in' LIMIT 1",
            (wa_message_id,),
        ).fetchone()
    return row is not None


# ------------------------------ orders ---------------------------------- #
def create_order(
    wa_id: str,
    customer_name: str | None,
    product: str | None,
    quantity: str | None,
    notes: str | None,
    raw_message: str | None,
) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO orders (wa_id, customer_name, product, quantity, notes, raw_message, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (wa_id, customer_name, product, quantity, notes, raw_message, _utcnow()),
        )
        return cur.lastrowid


# ----------------------------- faq_chunks ------------------------------- #
def replace_faq_chunks(chunks: list[dict]) -> None:
    """Kosongkan & isi ulang tabel FAQ dari sumber JSON klien."""
    with get_connection() as conn:
        conn.execute("DELETE FROM faq_chunks;")
        conn.executemany(
            "INSERT INTO faq_chunks (question, answer, category) VALUES (?, ?, ?)",
            [(c.get("question", ""), c.get("answer", ""), c.get("category")) for c in chunks],
        )


def get_all_faq() -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute("SELECT question, answer, category FROM faq_chunks").fetchall()
    return [dict(r) for r in rows]


# ------------------------- conversation_status -------------------------- #
def get_conversation_status(wa_id: str) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT wa_id, status, paused_until, updated_at FROM conversation_status WHERE wa_id = ?",
            (wa_id,),
        ).fetchone()
    return dict(row) if row else None


def set_conversation_status(wa_id: str, status: str, paused_until: str | None = None) -> None:
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO conversation_status (wa_id, status, paused_until, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(wa_id) DO UPDATE SET
                   status = excluded.status,
                   paused_until = excluded.paused_until,
                   updated_at = excluded.updated_at""",
            (wa_id, status, paused_until, _utcnow()),
        )

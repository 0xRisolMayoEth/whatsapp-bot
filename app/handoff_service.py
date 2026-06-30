"""Handoff ke admin manusia.

Memicu handoff bila:
  - pesan mengandung keyword sensitif (komplain, marah, minta admin, refund), ATAU
  - AI menandai dirinya tidak yakin (sinyal HANDOFF dari ai_service).

Saat handoff aktif, percakapan ditandai 'paused_for_human' dan auto-reply
dimatikan selama HANDOFF_PAUSE_MINUTES menit, lalu admin dinotifikasi.
"""

import logging
from datetime import datetime, timedelta, timezone

from .config import config
from . import database, notifier

logger = logging.getLogger(__name__)

# Keyword yang langsung memicu handoff ke manusia.
_HANDOFF_KEYWORDS = (
    "komplain", "complain", "kecewa", "marah", "kesal", "refund", "uang kembali",
    "tipu", "penipu", "lapor", "bicara admin", "bicara dengan admin", "ngomong sama admin",
    "mau admin", "manusia", "customer service", "cs ", "tolong dibantu admin",
    "gak puas", "tidak puas", "lambat", "belum sampai", "barang rusak", "salah kirim",
)


def keyword_triggered(message: str) -> bool:
    text = (message or "").lower()
    return any(kw in text for kw in _HANDOFF_KEYWORDS)


def is_paused(wa_id: str) -> bool:
    """True bila percakapan sedang di-pause untuk admin dan belum kedaluwarsa.

    Bila masa pause sudah lewat, status otomatis dikembalikan ke 'auto'.
    """
    status = database.get_conversation_status(wa_id)
    if not status or status["status"] != "paused_for_human":
        return False

    paused_until = status.get("paused_until")
    if not paused_until:
        return True  # di-pause tanpa batas waktu (mis. di-set manual)

    try:
        until = datetime.fromisoformat(paused_until)
    except ValueError:
        return True

    if datetime.now(timezone.utc) >= until:
        # Masa pause habis -> kembalikan ke mode auto.
        database.set_conversation_status(wa_id, "auto")
        logger.info("Pause untuk %s berakhir, kembali ke mode auto.", wa_id)
        return False
    return True


def trigger_handoff(wa_id: str, customer_name: str | None, message: str, reason: str) -> None:
    """Pause percakapan, set status, dan notifikasi admin."""
    until = datetime.now(timezone.utc) + timedelta(minutes=config.HANDOFF_PAUSE_MINUTES)
    database.set_conversation_status(wa_id, "paused_for_human", until.isoformat())

    text = (
        "🙋 BUTUH ADMIN (handoff)\n"
        f"Customer: {customer_name or '-'} ({wa_id})\n"
        f"Alasan: {reason}\n"
        f'Pesan terakhir: "{message}"\n'
        f"Auto-reply dimatikan {config.HANDOFF_PAUSE_MINUTES} menit. "
        "Mohon segera dibalas manual."
    )
    notifier.notify_admin(text)
    logger.info("Handoff dipicu untuk %s (alasan: %s)", wa_id, reason)


def handoff_reply_text() -> str:
    """Balasan yang dikirim ke customer saat handoff dipicu."""
    return (
        "Mohon maaf atas ketidaknyamanannya 🙏. Pesan Anda sudah kami teruskan ke "
        "admin kami dan akan segera dibantu secara langsung. Terima kasih atas kesabarannya."
    )

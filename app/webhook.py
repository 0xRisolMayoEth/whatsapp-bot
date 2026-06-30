"""Flask routes untuk WhatsApp Cloud API webhook.

  GET  /webhook  -> verifikasi token (saat mendaftarkan webhook di Meta)
  POST /webhook  -> terima pesan masuk, proses, balas otomatis
  GET  /health   -> health check untuk Nginx/monitoring

Alur pemrosesan satu pesan masuk diorkestrasi di handle_incoming_message().
"""

import logging
import time

from flask import Blueprint, request

from .config import config
from . import (
    ai_service,
    database,
    handoff_service,
    order_service,
    whatsapp_service,
)

logger = logging.getLogger(__name__)

webhook_bp = Blueprint("webhook", __name__)

# Throttle sederhana di memori: kapan terakhir kita membalas tiap nomor.
# Cukup untuk 1 instance / 1 klien (bukan multi-tenant).
_last_reply_at: dict[str, float] = {}


@webhook_bp.get("/health")
def health():
    return {"status": "ok"}, 200


@webhook_bp.get("/webhook")
def verify_webhook():
    """Verifikasi langganan webhook dari Meta (challenge-response)."""
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == config.VERIFY_TOKEN:
        logger.info("Webhook berhasil diverifikasi.")
        return challenge or "", 200
    logger.warning("Verifikasi webhook gagal (token tidak cocok).")
    return "Forbidden", 403


@webhook_bp.post("/webhook")
def receive_webhook():
    """Terima notifikasi pesan dari WhatsApp. Selalu balas 200 cepat.

    Penting: Meta akan retry jika tidak dapat 200, jadi kita tangkap semua
    error agar tidak memicu pengiriman ganda.
    """
    payload = request.get_json(silent=True) or {}
    try:
        _dispatch(payload)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error memproses webhook: %s", exc)
    return "EVENT_RECEIVED", 200


def _dispatch(payload: dict) -> None:
    """Telusuri struktur payload WhatsApp Cloud API dan proses tiap pesan."""
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})

            # Abaikan event status (sent/delivered/read) — bukan pesan masuk.
            if "messages" not in value:
                continue

            contacts = value.get("contacts", [])
            profile_name = None
            if contacts:
                profile_name = contacts[0].get("profile", {}).get("name")

            for message in value["messages"]:
                handle_incoming_message(message, profile_name)


def _extract_text(message: dict) -> str | None:
    """Ambil isi teks dari pesan. Saat ini hanya menangani tipe 'text'."""
    if message.get("type") == "text":
        return message.get("text", {}).get("body")
    return None


def _throttled(wa_id: str) -> bool:
    """True bila kita baru saja membalas nomor ini (anti-spam ke LLM/API)."""
    now = time.monotonic()
    last = _last_reply_at.get(wa_id, 0)
    if now - last < config.MIN_REPLY_INTERVAL_SECONDS:
        return True
    _last_reply_at[wa_id] = now
    return False


def handle_incoming_message(message: dict, profile_name: str | None) -> None:
    wa_id = message.get("from")
    wa_message_id = message.get("id")
    if not wa_id:
        return

    # Anti double-handle: Meta bisa mengirim ulang event yang sama.
    if database.is_duplicate_message(wa_message_id):
        logger.info("Pesan duplikat %s diabaikan.", wa_message_id)
        return

    text = _extract_text(message)

    # Log pesan masuk (apa pun tipenya) untuk keperluan review/debug.
    database.log_message(
        wa_id, "in", text or f"[non-text: {message.get('type')}]", message.get("type", "unknown"), wa_message_id
    )

    # Tandai sudah dibaca (centang biru) — best effort.
    if wa_message_id:
        whatsapp_service.mark_as_read(wa_message_id)

    # Tipe non-teks belum didukung untuk auto-reply.
    if not text:
        whatsapp_service.send_text(
            wa_id,
            "Mohon maaf, untuk saat ini kami hanya bisa memproses pesan teks ya 🙏. "
            "Silakan ketik pertanyaan atau pesanan Anda.",
        )
        return

    # Jika percakapan sedang dialihkan ke manusia, jangan auto-reply.
    if handoff_service.is_paused(wa_id):
        logger.info("Percakapan %s sedang paused_for_human, lewati auto-reply.", wa_id)
        return

    # Throttle: hindari spam balasan dalam waktu sangat singkat.
    if _throttled(wa_id):
        logger.info("Throttle aktif untuk %s, lewati.", wa_id)
        return

    # 1) Keyword handoff (komplain/marah/minta admin/refund).
    if handoff_service.keyword_triggered(text):
        handoff_service.trigger_handoff(wa_id, profile_name, text, reason="keyword sensitif")
        whatsapp_service.send_text(wa_id, handoff_service.handoff_reply_text())
        return

    # 2) Deteksi & catat pesanan.
    order = order_service.process_order(wa_id, profile_name, text)
    if order:
        whatsapp_service.send_text(wa_id, order_service.confirmation_text(order))
        return

    # 3) Balasan AI dengan RAG.
    result = ai_service.generate_reply(wa_id, text)
    whatsapp_service.send_text(wa_id, result["text"])

    # AI menandai dirinya tidak yakin -> handoff (pesan ke customer sudah sopan).
    if result.get("handoff"):
        handoff_service.trigger_handoff(wa_id, profile_name, text, reason="AI tidak yakin menjawab")

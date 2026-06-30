"""Notifikasi ke admin manusia: lewat WhatsApp dan/atau Telegram.

Channel dipilih lewat env ADMIN_NOTIFY_CHANNEL = whatsapp | telegram | both.
Modul kecil ini dipakai bersama oleh order_service dan handoff_service.
"""

import logging

import requests

from .config import config
from . import whatsapp_service

logger = logging.getLogger(__name__)


def _notify_telegram(text: str) -> None:
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        logger.warning("Telegram dipilih tapi token/chat_id belum diisi.")
        return
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": config.TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"},
            timeout=10,
        )
        if resp.status_code >= 400:
            logger.error("Telegram API error %s: %s", resp.status_code, resp.text)
    except requests.RequestException as exc:
        logger.error("Gagal kirim notifikasi Telegram: %s", exc)


def _notify_whatsapp(text: str) -> None:
    if not config.ADMIN_PHONE_NUMBER:
        logger.warning("WhatsApp dipilih tapi ADMIN_PHONE_NUMBER belum diisi.")
        return
    # log=False agar notifikasi internal ke admin tidak mengotori log chat customer.
    whatsapp_service.send_text(config.ADMIN_PHONE_NUMBER, text, log=False)


def notify_admin(text: str) -> None:
    """Kirim teks notifikasi ke admin sesuai channel yang dikonfigurasi."""
    channel = config.ADMIN_NOTIFY_CHANNEL
    if channel in ("whatsapp", "both"):
        _notify_whatsapp(text)
    if channel in ("telegram", "both"):
        _notify_telegram(text)
    if channel not in ("whatsapp", "telegram", "both"):
        logger.warning("ADMIN_NOTIFY_CHANNEL tidak dikenal: %s", channel)

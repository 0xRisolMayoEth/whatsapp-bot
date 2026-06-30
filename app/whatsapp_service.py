"""Klien WhatsApp Business Cloud API resmi (Meta Graph API).

Hanya berisi pemanggilan HTTP ke endpoint resmi:
  POST /{PHONE_NUMBER_ID}/messages
Tidak memakai library unofficial apa pun.
"""

import logging

import requests

from .config import config
from . import database

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = 15


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {config.WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }


def _post(payload: dict) -> dict | None:
    """Kirim payload ke Cloud API. Kembalikan JSON response, atau None bila gagal."""
    try:
        resp = requests.post(
            config.whatsapp_api_url,
            headers=_headers(),
            json=payload,
            timeout=_DEFAULT_TIMEOUT,
        )
        if resp.status_code >= 400:
            logger.error("WhatsApp API error %s: %s", resp.status_code, resp.text)
            return None
        return resp.json()
    except requests.RequestException as exc:
        logger.error("Gagal memanggil WhatsApp API: %s", exc)
        return None


def send_text(to: str, body: str, log: bool = True) -> dict | None:
    """Kirim pesan teks biasa ke nomor customer (format internasional tanpa +)."""
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "text",
        "text": {"preview_url": False, "body": body},
    }
    result = _post(payload)
    if log and result is not None:
        wa_msg_id = None
        try:
            wa_msg_id = result["messages"][0]["id"]
        except (KeyError, IndexError, TypeError):
            pass
        database.log_message(to, "out", body, "text", wa_msg_id)
    return result


def send_template(to: str, template_name: str, language_code: str = "id", components: list | None = None) -> dict | None:
    """Kirim pesan berbasis template yang sudah disetujui Meta.

    Berguna untuk memulai percakapan di luar jendela 24 jam (mis. notifikasi).
    """
    template: dict = {"name": template_name, "language": {"code": language_code}}
    if components:
        template["components"] = components
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": template,
    }
    return _post(payload)


def mark_as_read(message_id: str) -> dict | None:
    """Tandai pesan masuk sebagai 'read' (centang biru) agar UX lebih natural."""
    payload = {
        "messaging_product": "whatsapp",
        "status": "read",
        "message_id": message_id,
    }
    return _post(payload)

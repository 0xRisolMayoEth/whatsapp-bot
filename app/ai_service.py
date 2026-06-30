"""Layanan LLM via OpenRouter (memakai library `openai` dengan base_url OpenRouter).

Bertanggung jawab atas:
  - merangkai prompt (system persona + konteks FAQ/RAG + riwayat chat singkat),
  - memanggil LLM untuk membuat balasan,
  - mengekstrak detail pesanan dalam format JSON (dipakai order_service).
"""

import json
import logging

from openai import OpenAI

from .config import config
from . import database, rag_service

logger = logging.getLogger(__name__)

# Token yang diminta dari model bila ia tidak yakin / tidak punya info.
# Dipakai sebagai sinyal handoff ke manusia (lihat handoff_service).
HANDOFF_TOKEN = "[HANDOFF]"

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=config.LLM_API_KEY, base_url=config.LLM_BASE_URL)
    return _client


def load_system_prompt() -> str:
    try:
        with open(config.SYSTEM_PROMPT_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        logger.warning("system_prompt.txt tidak ditemukan, memakai prompt default minimal.")
        return "Kamu adalah asisten customer service yang ramah dan membantu dalam Bahasa Indonesia."


def _build_messages(wa_id: str, user_message: str) -> list[dict]:
    system_prompt = load_system_prompt()
    faq_context = rag_service.build_context(user_message)

    # Instruksi tambahan untuk kontrol biaya & sinyal handoff.
    guardrails = (
        "\n\nATURAN TEKNIS:\n"
        "- Jawab maksimal 3-4 kalimat.\n"
        f"- Jika kamu TIDAK punya informasi yang cukup di FAQ untuk menjawab, "
        f"atau pertanyaan butuh keputusan admin (harga khusus, komplain, refund), "
        f"awali balasanmu dengan token {HANDOFF_TOKEN} lalu beri kalimat singkat "
        f"bahwa admin akan membantu."
    )
    system_content = system_prompt + guardrails
    if faq_context:
        system_content += (
            "\n\nINFORMASI FAQ TOKO (gunakan ini sebagai sumber jawaban):\n" + faq_context
        )

    messages: list[dict] = [{"role": "system", "content": system_content}]

    # Riwayat chat singkat (5 terakhir, kontrol biaya). Pesan terbaru sudah
    # tersimpan oleh webhook sebelum memanggil ini, jadi kita ambil sebelumnya.
    history = database.get_recent_messages(wa_id, config.HISTORY_LIMIT)
    for msg in history:
        role = "user" if msg["direction"] == "in" else "assistant"
        if msg["body"]:
            messages.append({"role": role, "content": msg["body"]})

    # Pastikan pesan terbaru ada sebagai giliran user paling akhir.
    if not (messages[-1]["role"] == "user" and messages[-1]["content"] == user_message):
        messages.append({"role": "user", "content": user_message})

    return messages


def generate_reply(wa_id: str, user_message: str) -> dict:
    """Hasilkan balasan AI. Kembalikan {"text": str, "handoff": bool}."""
    messages = _build_messages(wa_id, user_message)
    try:
        completion = _get_client().chat.completions.create(
            model=config.LLM_MODEL,
            messages=messages,
            max_tokens=config.LLM_MAX_TOKENS,
            temperature=config.LLM_TEMPERATURE,
        )
        text = (completion.choices[0].message.content or "").strip()
    except Exception as exc:  # noqa: BLE001 — jangan sampai webhook crash
        logger.error("Gagal generate balasan LLM: %s", exc)
        return {
            "text": "Mohon maaf, sistem sedang sibuk. Admin kami akan segera membantu Anda. 🙏",
            "handoff": True,
        }

    handoff = HANDOFF_TOKEN in text
    if handoff:
        text = text.replace(HANDOFF_TOKEN, "").strip()
    if not text:
        text = "Baik, mohon ditunggu ya. Admin kami akan segera membantu Anda. 🙏"
    return {"text": text, "handoff": handoff}


def extract_order(user_message: str) -> dict | None:
    """Minta LLM mengekstrak detail pesanan dari pesan customer.

    Kembalikan dict {is_order, product, quantity, notes} atau None bila gagal.
    """
    system = (
        "Kamu adalah parser pesanan. Dari pesan customer toko, tentukan apakah ia "
        "sedang MEMESAN/MEMBELI produk. Balas HANYA JSON valid tanpa teks lain, "
        'dengan skema: {"is_order": true/false, "product": "nama produk atau null", '
        '"quantity": "jumlah sebagai teks atau null", "notes": "catatan tambahan atau null"}. '
        "Jika pesan hanya bertanya (bukan memesan), set is_order=false."
    )
    try:
        completion = _get_client().chat.completions.create(
            model=config.LLM_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
            max_tokens=120,
            temperature=0,
            response_format={"type": "json_object"},
        )
        raw = (completion.choices[0].message.content or "").strip()
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("is_order"):
            return data
        return None
    except json.JSONDecodeError:
        logger.warning("Output ekstraksi pesanan bukan JSON valid.")
        return None
    except Exception as exc:  # noqa: BLE001
        logger.error("Gagal ekstraksi pesanan: %s", exc)
        return None

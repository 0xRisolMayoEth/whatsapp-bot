"""Konfigurasi terpusat: baca variabel dari file .env.

Semua bagian aplikasi mengambil konfigurasi dari sini, sehingga
kustomisasi per-klien cukup dilakukan lewat file .env tanpa
menyentuh kode.
"""

import os

from dotenv import load_dotenv

# Muat .env dari root project (kalau ada). Di produksi (systemd) variabel
# bisa juga di-inject langsung, load_dotenv tidak menimpa yang sudah ada.
load_dotenv()


def _get_bool(key: str, default: bool = False) -> bool:
    return os.getenv(key, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _get_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, default))
    except (TypeError, ValueError):
        return default


def _get_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, default))
    except (TypeError, ValueError):
        return default


class Config:
    # --- WhatsApp Cloud API ---
    WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
    PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID", "")
    VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "")
    GRAPH_API_VERSION = os.getenv("GRAPH_API_VERSION", "v21.0")

    @property
    def whatsapp_api_url(self) -> str:
        return (
            f"https://graph.facebook.com/{self.GRAPH_API_VERSION}"
            f"/{self.PHONE_NUMBER_ID}/messages"
        )

    # --- LLM / OpenRouter ---
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
    LLM_MODEL = os.getenv("LLM_MODEL", "deepseek/deepseek-chat")
    LLM_MAX_TOKENS = _get_int("LLM_MAX_TOKENS", 150)
    LLM_TEMPERATURE = _get_float("LLM_TEMPERATURE", 0.3)

    # --- Notifikasi Admin ---
    ADMIN_NOTIFY_CHANNEL = os.getenv("ADMIN_NOTIFY_CHANNEL", "whatsapp").strip().lower()
    ADMIN_PHONE_NUMBER = os.getenv("ADMIN_PHONE_NUMBER", "")
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

    # --- Perilaku Bot ---
    FAQ_FILE = os.getenv("FAQ_FILE", "data/faq_template.json")
    HISTORY_LIMIT = _get_int("HISTORY_LIMIT", 5)
    RAG_TOP_K = _get_int("RAG_TOP_K", 3)
    HANDOFF_PAUSE_MINUTES = _get_int("HANDOFF_PAUSE_MINUTES", 30)
    MIN_REPLY_INTERVAL_SECONDS = _get_float("MIN_REPLY_INTERVAL_SECONDS", 2)

    # --- Database & Server ---
    DATABASE_PATH = os.getenv("DATABASE_PATH", "data/bot.db")
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = _get_int("PORT", 5000)
    FLASK_DEBUG = _get_bool("FLASK_DEBUG", False)

    # Lokasi system prompt persona (relatif terhadap root project)
    SYSTEM_PROMPT_FILE = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "app",
        "persona",
        "system_prompt.txt",
    )

    def validate(self) -> list[str]:
        """Kembalikan daftar peringatan untuk konfigurasi yang belum diisi."""
        warnings = []
        if not self.WHATSAPP_TOKEN:
            warnings.append("WHATSAPP_TOKEN belum diisi.")
        if not self.PHONE_NUMBER_ID:
            warnings.append("PHONE_NUMBER_ID belum diisi.")
        if not self.VERIFY_TOKEN:
            warnings.append("VERIFY_TOKEN belum diisi.")
        if not self.LLM_API_KEY:
            warnings.append("LLM_API_KEY belum diisi.")
        if self.ADMIN_NOTIFY_CHANNEL in ("whatsapp", "both") and not self.ADMIN_PHONE_NUMBER:
            warnings.append("ADMIN_PHONE_NUMBER kosong padahal channel notifikasi WhatsApp aktif.")
        if self.ADMIN_NOTIFY_CHANNEL in ("telegram", "both") and (
            not self.TELEGRAM_BOT_TOKEN or not self.TELEGRAM_CHAT_ID
        ):
            warnings.append("TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID kosong padahal channel Telegram aktif.")
        return warnings


config = Config()

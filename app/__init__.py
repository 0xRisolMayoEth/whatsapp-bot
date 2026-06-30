"""App factory: inisialisasi Flask, database, dan knowledge base FAQ."""

import logging

from flask import Flask

from .config import config
from . import database, rag_service
from .webhook import webhook_bp


def create_app() -> Flask:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger(__name__)

    app = Flask(__name__)

    # Peringatkan jika ada konfigurasi penting yang belum diisi (tidak fatal,
    # agar tetap bisa dijalankan untuk pengecekan dasar).
    for warning in config.validate():
        logger.warning("KONFIGURASI: %s", warning)

    # Siapkan database & muat FAQ klien ke tabel faq_chunks.
    database.init_db()
    rag_service.load_faq_from_file()

    app.register_blueprint(webhook_bp)
    logger.info("WhatsApp AI Bot siap. Model LLM: %s", config.LLM_MODEL)
    return app

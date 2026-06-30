"""Entry point untuk menjalankan bot.

Development lokal:
    python run.py

Produksi (VPS) gunakan gunicorn (lihat README):
    gunicorn -w 2 -b 127.0.0.1:5000 "run:app"
"""

from app import create_app
from app.config import config

app = create_app()

if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=config.FLASK_DEBUG)

"""RAG sederhana berbasis kemiripan kata kunci (token overlap).

Sengaja TIDAK memakai embedding/vector DB agar:
  - tidak ada biaya/latency API tambahan,
  - tidak ada dependency berat,
  - cukup akurat untuk knowledge base FAQ klien yang relatif kecil.

Jika klien punya FAQ sangat besar dan butuh akurasi lebih, bagian ini
bisa diganti embedding tanpa mengubah pemanggilnya (kontrak fungsi tetap).
"""

import json
import logging
import math
import re
from collections import Counter

from .config import config
from . import database

logger = logging.getLogger(__name__)

# Kata umum bahasa Indonesia yang tidak membantu pencocokan (stopwords ringan).
_STOPWORDS = {
    "yang", "dan", "di", "ke", "dari", "untuk", "dengan", "ini", "itu", "ada",
    "apa", "apakah", "bisa", "tidak", "ya", "saya", "kamu", "aku", "mau", "ingin",
    "gimana", "bagaimana", "berapa", "kapan", "dimana", "kah", "nya", "atau",
    "pada", "akan", "sudah", "juga", "kalau", "jika", "the", "a", "is", "are",
}

_token_re = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    tokens = _token_re.findall((text or "").lower())
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 1]


def load_faq_from_file() -> int:
    """Muat FAQ dari file JSON klien ke tabel faq_chunks. Kembalikan jumlah entri.

    Format file: list objek {"question": "...", "answer": "...", "category": "..."}.
    """
    try:
        with open(config.FAQ_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        logger.warning("File FAQ tidak ditemukan: %s", config.FAQ_FILE)
        return 0
    except json.JSONDecodeError as exc:
        logger.error("File FAQ bukan JSON valid: %s", exc)
        return 0

    if not isinstance(data, list):
        logger.error("FAQ harus berupa list JSON.")
        return 0

    chunks = [c for c in data if c.get("question") and c.get("answer")]
    database.replace_faq_chunks(chunks)
    logger.info("Memuat %d entri FAQ dari %s", len(chunks), config.FAQ_FILE)
    return len(chunks)


def _score(query_tokens: list[str], faq: dict) -> float:
    """Skor relevansi: overlap token query dengan (question+answer),
    diberi bobot lebih ke 'question', dinormalisasi terhadap panjang query."""
    if not query_tokens:
        return 0.0
    q_counter = Counter(query_tokens)
    question_tokens = set(_tokenize(faq.get("question", "")))
    answer_tokens = set(_tokenize(faq.get("answer", "")))

    score = 0.0
    for token, count in q_counter.items():
        if token in question_tokens:
            score += 2.0 * count  # cocok di pertanyaan FAQ lebih bernilai
        elif token in answer_tokens:
            score += 1.0 * count
    # Normalisasi ringan agar tidak bias ke query panjang.
    return score / math.sqrt(len(query_tokens))


def retrieve(query: str, top_k: int | None = None) -> list[dict]:
    """Kembalikan hingga top_k FAQ paling relevan dengan query.

    Hanya mengembalikan yang skornya > 0 agar konteks tidak terisi noise.
    """
    top_k = top_k or config.RAG_TOP_K
    faqs = database.get_all_faq()
    if not faqs:
        return []

    query_tokens = _tokenize(query)
    scored = [(_score(query_tokens, faq), faq) for faq in faqs]
    scored = [(s, f) for s, f in scored if s > 0]
    scored.sort(key=lambda x: x[0], reverse=True)
    return [faq for _, faq in scored[:top_k]]


def build_context(query: str, top_k: int | None = None) -> str:
    """Rangkai FAQ relevan menjadi blok teks untuk disisipkan ke prompt LLM."""
    results = retrieve(query, top_k)
    if not results:
        return ""
    lines = []
    for i, faq in enumerate(results, 1):
        cat = f" [{faq['category']}]" if faq.get("category") else ""
        lines.append(f"{i}. Q: {faq['question']}{cat}\n   A: {faq['answer']}")
    return "\n".join(lines)

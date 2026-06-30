"""Deteksi & pencatatan pesanan sederhana.

Alur:
  1. Cek cepat lewat keyword apakah pesan berpotensi pesanan (hemat panggilan LLM).
  2. Bila ya, minta LLM mengekstrak {product, quantity, notes}.
  3. Simpan ke tabel orders (status 'pending'), kirim konfirmasi ke customer,
     dan notifikasi ke admin.
"""

import logging

from . import ai_service, database, notifier

logger = logging.getLogger(__name__)

# Kata pemicu kemungkinan pesanan. Filter murah sebelum memanggil LLM.
_ORDER_KEYWORDS = (
    "pesan", "order", "beli", "mau ambil", "checkout", "co ", "booking",
    "pre order", "preorder", "po ", "mau yang", "minta dikirim",
)


def looks_like_order(message: str) -> bool:
    text = (message or "").lower()
    return any(kw in text for kw in _ORDER_KEYWORDS)


def process_order(wa_id: str, customer_name: str | None, message: str) -> dict | None:
    """Proses kemungkinan pesanan. Kembalikan dict order tersimpan, atau None.

    Mengembalikan None bila pesan ternyata bukan pesanan (mis. hanya bertanya).
    """
    if not looks_like_order(message):
        return None

    extracted = ai_service.extract_order(message)
    if not extracted:
        return None  # keyword cocok tapi LLM menilai bukan pesanan nyata

    product = extracted.get("product")
    quantity = extracted.get("quantity")
    notes = extracted.get("notes")

    order_id = database.create_order(
        wa_id=wa_id,
        customer_name=customer_name,
        product=product,
        quantity=quantity,
        notes=notes,
        raw_message=message,
    )

    _notify_admin_new_order(order_id, wa_id, customer_name, product, quantity, notes)

    return {
        "order_id": order_id,
        "product": product,
        "quantity": quantity,
        "notes": notes,
    }


def confirmation_text(order: dict) -> str:
    """Teks konfirmasi otomatis untuk dikirim ke customer."""
    parts = ["Terima kasih, pesanan Anda kami catat ✅"]
    if order.get("product"):
        qty = f" ({order['quantity']})" if order.get("quantity") else ""
        parts.append(f"Produk: {order['product']}{qty}")
    if order.get("notes"):
        parts.append(f"Catatan: {order['notes']}")
    parts.append(
        f"No. pesanan: #{order['order_id']}. Admin kami akan segera mengonfirmasi "
        "total harga dan ongkir. 🙏"
    )
    return "\n".join(parts)


def _notify_admin_new_order(order_id, wa_id, customer_name, product, quantity, notes) -> None:
    text = (
        "🛒 PESANAN BARU\n"
        f"No: #{order_id}\n"
        f"Customer: {customer_name or '-'} ({wa_id})\n"
        f"Produk: {product or '-'}\n"
        f"Jumlah: {quantity or '-'}\n"
        f"Catatan: {notes or '-'}\n"
        "Status: pending"
    )
    notifier.notify_admin(text)

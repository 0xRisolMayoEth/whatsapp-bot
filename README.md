# WhatsApp AI Bot — Template untuk UMKM

Bot WhatsApp yang otomatis membalas chat customer, menjawab FAQ produk/layanan,
mencatat pesanan sederhana, dan bisa alih-tugas (*handoff*) ke admin manusia.
Dibangun di atas **WhatsApp Business Cloud API resmi dari Meta** (bukan library
unofficial), sehingga stabil dan aman untuk produksi.

Template ini dirancang **reusable**: untuk klien baru cukup ubah `.env`,
`data/faq_template.json`, dan `app/persona/system_prompt.txt` — kode tidak perlu disentuh.

> Model: **1 bot = 1 instance = 1 klien** (belum multi-tenant, sesuai versi awal).

---

## Daftar Isi
1. [Fitur](#fitur)
2. [Arsitektur & Struktur Proyek](#arsitektur--struktur-proyek)
3. [Kustomisasi per Klien](#kustomisasi-per-klien)
4. [Setup Meta Developer App (dapat Token & Phone Number ID)](#setup-meta-developer-app)
5. [Setup Lokal / `.env`](#setup-lokal--env)
6. [Deploy ke VPS Ubuntu (systemd + Nginx)](#deploy-ke-vps-ubuntu)
7. [Daftarkan Webhook di Meta](#daftarkan-webhook-di-meta)
8. [Testing Manual](#testing-manual)
9. [Troubleshooting](#troubleshooting)

---

## Fitur
- ✅ **Webhook verification & receive** sesuai format WhatsApp Cloud API terbaru.
- ✅ **AI response dengan RAG sederhana** — cari FAQ paling relevan (keyword/token
  overlap, tanpa biaya embedding) + riwayat 5 pesan terakhir, lalu generate jawaban.
- ✅ **Deteksi & catat pesanan** — ekstraksi produk/jumlah/catatan via LLM, simpan ke
  SQLite (status `pending`), konfirmasi otomatis ke customer + notifikasi admin.
- ✅ **Handoff ke manusia** — keyword komplain/refund/minta admin **atau** AI tidak
  yakin → auto-reply dimatikan 30 menit + notifikasi admin.
- ✅ **Rate limiting & cost control** — batas riwayat, batas token jawaban (~150),
  throttle antar balasan.
- ✅ **Logging** — semua pesan masuk/keluar tercatat di SQLite dengan timestamp.
- ✅ **Notifikasi admin via WhatsApp ATAU Telegram** (pilih lewat `.env`).

---

## Arsitektur & Struktur Proyek

```
whatsapp-bot/
├── app/
│   ├── __init__.py          # app factory: init Flask, DB, load FAQ
│   ├── config.py            # baca .env
│   ├── webhook.py           # Flask routes: GET verify, POST receive + orkestrasi
│   ├── whatsapp_service.py  # kirim pesan/template, mark as read (Cloud API resmi)
│   ├── ai_service.py        # generate balasan + ekstraksi order via OpenRouter
│   ├── rag_service.py       # load FAQ + retrieve konteks relevan
│   ├── order_service.py     # deteksi intent order, simpan ke DB
│   ├── handoff_service.py   # deteksi komplain/uncertain, pause percakapan
│   ├── notifier.py          # notifikasi admin (WhatsApp/Telegram)
│   ├── database.py          # SQLite: messages, orders, faq_chunks, conversation_status
│   └── persona/
│       └── system_prompt.txt
├── data/
│   └── faq_template.json    # contoh FAQ klien
├── .env.example
├── requirements.txt
├── run.py
└── README.md
```

**Alur sebuah pesan masuk** (`app/webhook.py`):
1. Dedupe (Meta bisa retry) → log pesan masuk → `mark_as_read`.
2. Jika percakapan sedang `paused_for_human` → diam (admin yang balas).
3. Throttle → cek keyword **handoff** → cek **order** → kalau bukan keduanya, **AI reply** (RAG).

---

## Kustomisasi per Klien
Hanya 3 hal yang perlu diubah:

| Apa | File | Isi |
|-----|------|-----|
| Identitas & tone bot | `app/persona/system_prompt.txt` | Nama bisnis, gaya bahasa, batasan |
| Knowledge base | `data/faq_template.json` | List `{question, answer, category}` |
| Kredensial & perilaku | `.env` | Token, model, channel notifikasi, dll |

Setelah mengubah `faq_template.json` atau `system_prompt.txt`, **restart service**
agar FAQ dimuat ulang (`sudo systemctl restart whatsapp-bot`).

---

## Setup Meta Developer App

> Tujuan: mendapatkan **`WHATSAPP_TOKEN`** dan **`PHONE_NUMBER_ID`**.

1. **Buat akun & app**
   - Masuk ke <https://developers.facebook.com/> → *My Apps* → **Create App**.
   - Pilih tipe **Business** → isi nama app → Create.
2. **Tambahkan produk WhatsApp**
   - Di dashboard app → **Add Product** → pilih **WhatsApp** → *Set up*.
3. **Ambil kredensial (API Setup)**
   - Buka **WhatsApp → API Setup**.
   - Di sana tersedia **test phone number** gratis dari Meta. Catat:
     - **Phone number ID** → ini nilai `PHONE_NUMBER_ID` (bukan nomornya).
     - **Temporary access token** (berlaku 24 jam) → `WHATSAPP_TOKEN` untuk testing.
   - Tambahkan **nomor HP Anda** sebagai *recipient* di bagian "To", verifikasi via kode,
     supaya bisa terima pesan dari test number.
4. **Token permanen untuk produksi** (wajib sebelum jualan ke klien)
   - Buka **Business Settings → Users → System Users** → buat *System User* (role Admin).
   - **Add Assets** → pilih app WhatsApp → beri izin penuh.
   - **Generate New Token** → pilih app → centang scope `whatsapp_business_messaging`
     dan `whatsapp_business_management` → token ini **tidak kedaluwarsa** → jadikan `WHATSAPP_TOKEN`.
5. **Daftarkan nomor WhatsApp bisnis klien** (produksi)
   - **WhatsApp → API Setup → Add phone number**, verifikasi nomor bisnis klien.
   - Phone Number ID dari nomor ini yang dipakai di produksi.

> 💡 Untuk mengirim pesan **pertama** ke customer di luar jendela 24 jam, Meta
> mewajibkan **message template** yang disetujui (lihat `whatsapp_service.send_template`).
> Balasan dalam 24 jam setelah customer chat tidak perlu template.

---

## Setup Lokal / `.env`

```bash
git clone <repo-anda> whatsapp-bot && cd whatsapp-bot
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
nano .env          # isi WHATSAPP_TOKEN, PHONE_NUMBER_ID, VERIFY_TOKEN, LLM_API_KEY, dll
```

Variabel penting di `.env` (lihat `.env.example` untuk daftar lengkap + komentar):

| Variabel | Keterangan |
|----------|------------|
| `WHATSAPP_TOKEN` | Access token dari Meta |
| `PHONE_NUMBER_ID` | Phone Number ID (bukan nomor) |
| `VERIFY_TOKEN` | String bebas buatan Anda untuk verifikasi webhook |
| `LLM_API_KEY` | API key OpenRouter (<https://openrouter.ai/keys>) |
| `LLM_MODEL` | Default `deepseek/deepseek-chat`, bisa diganti |
| `ADMIN_NOTIFY_CHANNEL` | `whatsapp` / `telegram` / `both` |
| `ADMIN_PHONE_NUMBER` | Nomor admin (format `62...`, tanpa `+`) |

Jalankan lokal:
```bash
python run.py        # http://127.0.0.1:5000
```

Agar Meta bisa menjangkau webhook lokal saat development, pakai tunnel publik:
```bash
ngrok http 5000      # pakai URL https-nya sebagai Callback URL di Meta
```

---

## Deploy ke VPS Ubuntu

Asumsi: VPS Ubuntu 22.04, domain/subdomain mengarah ke IP VPS (mis. `bot.namaklien.com`).

### 1. Siapkan kode & virtualenv
```bash
sudo apt update && sudo apt install -y python3.11 python3.11-venv nginx
sudo mkdir -p /opt/whatsapp-bot && sudo chown $USER:$USER /opt/whatsapp-bot
git clone <repo-anda> /opt/whatsapp-bot && cd /opt/whatsapp-bot
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env       # isi kredensial produksi
```

### 2. systemd service (gunicorn)
Buat file `/etc/systemd/system/whatsapp-bot.service`:
```ini
[Unit]
Description=WhatsApp AI Bot (gunicorn)
After=network.target

[Service]
User=www-data
Group=www-data
WorkingDirectory=/opt/whatsapp-bot
Environment="PATH=/opt/whatsapp-bot/.venv/bin"
ExecStart=/opt/whatsapp-bot/.venv/bin/gunicorn -w 2 -b 127.0.0.1:5000 "run:app"
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```
Pastikan folder bisa ditulis service (DB SQLite):
```bash
sudo chown -R www-data:www-data /opt/whatsapp-bot/data
sudo systemctl daemon-reload
sudo systemctl enable --now whatsapp-bot
sudo systemctl status whatsapp-bot       # pastikan active (running)
```

### 3. Nginx reverse proxy
Buat `/etc/nginx/sites-available/whatsapp-bot`:
```nginx
server {
    listen 80;
    server_name bot.namaklien.com;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```
Aktifkan + HTTPS (Meta **wajib** HTTPS untuk webhook):
```bash
sudo ln -s /etc/nginx/sites-available/whatsapp-bot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d bot.namaklien.com      # otomatis pasang sertifikat SSL
```

### 4. Update kode di kemudian hari
```bash
cd /opt/whatsapp-bot && git pull
.venv/bin/pip install -r requirements.txt
sudo systemctl restart whatsapp-bot
```

---

## Daftarkan Webhook di Meta
1. Meta dashboard → **WhatsApp → Configuration → Webhook → Edit**.
2. **Callback URL**: `https://bot.namaklien.com/webhook`
3. **Verify token**: samakan persis dengan `VERIFY_TOKEN` di `.env`.
4. Klik **Verify and Save** (server harus sudah jalan; endpoint GET akan dipanggil).
5. Di **Webhook fields**, **Subscribe** ke field **`messages`**.

---

## Testing Manual
Karena butuh akun Meta asli, lakukan tes berikut secara manual:

1. **Health check**
   `curl https://bot.namaklien.com/health` → `{"status":"ok"}`.
2. **Verifikasi webhook** — saat klik *Verify and Save* di Meta harus sukses (cek log:
   `journalctl -u whatsapp-bot -f` → "Webhook berhasil diverifikasi").
3. **Chat FAQ** — dari nomor yang terdaftar, kirim *"jam buka berapa?"* → bot menjawab
   berdasarkan FAQ.
4. **Riwayat/konteks** — kirim pertanyaan lanjutan tanpa mengulang konteks, pastikan
   bot nyambung (5 pesan terakhir dipakai).
5. **Order** — kirim *"mau pesan 2 box produk X"* → terima konfirmasi `#nomor`,
   admin terima notifikasi, dan cek tabel: `sqlite3 data/bot.db "SELECT * FROM orders;"`.
6. **Handoff keyword** — kirim *"saya kecewa mau refund"* → bot kirim pesan handoff,
   admin dapat notifikasi, dan auto-reply mati. Kirim pesan lagi dalam 30 menit →
   bot **tidak** membalas. Cek: `sqlite3 data/bot.db "SELECT * FROM conversation_status;"`.
7. **Handoff uncertain** — tanya hal di luar FAQ (mis. *"bisa custom warna gak?"* jika
   tak ada di FAQ) → bot mengarahkan ke admin + handoff.
8. **Logging** — `sqlite3 data/bot.db "SELECT direction, body FROM messages ORDER BY id DESC LIMIT 10;"`.

---

## Troubleshooting
| Gejala | Kemungkinan penyebab |
|--------|----------------------|
| Verify webhook gagal | `VERIFY_TOKEN` beda dengan di Meta, atau server belum jalan/HTTPS belum aktif |
| Pesan masuk tapi tak dibalas | Token WA salah/kedaluwarsa, nomor pengirim belum terdaftar (test number), atau percakapan sedang `paused_for_human` |
| Bot tak menjawab FAQ dengan benar | Perbarui `data/faq_template.json` lalu restart service |
| Error LLM di log | `LLM_API_KEY` OpenRouter salah/saldo habis, atau `LLM_MODEL` tidak tersedia |
| Admin tak dapat notifikasi | Cek `ADMIN_NOTIFY_CHANNEL` + `ADMIN_PHONE_NUMBER`/Telegram token |

Lihat log real-time: `sudo journalctl -u whatsapp-bot -f`

# Setup — pantau alamat donasimu dalam 10 menit

## 1. Install

Python 3.11+ dibutuhkan (3.12 teruji).

```bash
git clone https://github.com/ixuxoinzo/satswatch.git
cd satswatch
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
```

## 2. Tambah alamat yang dipantau

Alamat apa saja: alamat donasi, cold storage, alamat terima dari dompet
apa pun. SatsWatch tidak pernah meminta private key — kalau ada yang
memintanya, itu bukan SatsWatch.

```bash
satswatch add bc1qxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx --label donations
satswatch list
```

## 3. (Opsional) Aktifkan pengumuman Nostr

Tanpa kunci Nostr, `satswatch once` / `run` tetap mendeteksi transaksi
dan mencetaknya — hanya tidak mempublikasikan apa pun.

Buat kunci rahasia dengan tool standar apa pun, misalnya:

```bash
openssl rand -hex 32
```

Simpan hasilnya di environment (jangan tulis ke file config):

```bash
export SATSWATCH_NOSTR_KEY=<64 karakter hex>
satswatch status   # menampilkan npub identitasmu
```

Kunci ini hanya menandatangani pengumuman Nostr (NIP-01). Kunci ini
tidak bisa memindahkan Bitcoin — Bitcoin dan Nostr memakai kurva yang
sama (secp256k1) tapi kunci Nostr-mu tidak terkait dengan dompetmu.

## 4. Cek sekali, lalu jalankan daemon

```bash
satswatch once          # cek satu kali, tampilkan alert baru
satswatch once --dry-run  # deteksi saja, jangan publish ke Nostr
satswatch run           # daemon: poll tiap 60 detik (Ctrl-C untuk berhenti)
```

## 5. Menjalankan di latar (systemd, contoh)

```ini
# ~/.config/systemd/user/satswatch.service
[Unit]
Description=SatsWatch Bitcoin monitor
After=network-online.target

[Service]
Type=simple
Environment=SATSWATCH_NOSTR_KEY=<kuncimu>
ExecStart=/home/USER/satswatch/.venv/bin/satswatch run
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable --now satswatch
journalctl --user -u satswatch -f
```

## 6. Pakai node Esplora sendiri (opsional)

Kalau tidak mau bergantung ke mempool.space, jalankan Esplora/mempool
lokal dan arahkan config ke sana:

```toml
# ~/.config/satswatch/config.toml
esplora_url = "http://localhost:3000/api"
```

## Troubleshooting

- **`mempool.space` tidak bisa dijangkau / 429**: API publik punya rate
  limit dari IP bersama. SatsWatch retry otomatis dengan backoff;
  kalau tetap gagal, coba `esplora_url` lain (mis.
  `https://blockstream.info/api`) atau node lokal.
- **Tidak ada alert padahal ada transaksi**: cek `satswatch status`
  (alamatnya benar?), lalu `satswatch once -v` untuk log detail.
  Transaksi yang sudah pernah dilihat tidak diumumkan ulang — itu
  disengaja (anti-duplikat).
- **Relay menolak event**: beberapa relay butuh autentikasi (NIP-42)
  atau membatasi kind 1 dari pubkey baru. Coba relay lain di config.

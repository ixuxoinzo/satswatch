# How it works

## Alur data

```
mempool.space / Esplora ──poll──▶ Watcher ──baru?──▶ SQLite (seen_txs)
                                        │
                                        ▼
                                   Nostr event (NIP-01)
                                   ditandatangani BIP-340
                                        │
                                        ▼
                                   relay (websocket)
```

## Modul

| Modul | Tugas |
| --- | --- |
| `mempool.py` | Client HTTP ke API Esplora-compatible. Retry + backoff eksponensial untuk 429/5xx dan error koneksi. Paginasi `txs/chain` (25 tx/halaman, maks 40 halaman). |
| `state.py` | SQLite: `watched_addresses`, `seen_txs` (txid + alamat, arah, jumlah, konfirmasi, sudah diumumkan?), `meta` (tip height terakhir). |
| `watcher.py` | Loop poll. Untuk tiap alamat: ambil tx terbaru → `analyze_tx` → kalau txid belum pernah dilihat, simpan; kalau net ≠ 0, buat alert; publish ke Nostr kalau kunci + relay dikonfigurasi. |
| `schnorr.py` | BIP-340 murni Python (tidak ada dependensi kripto). Diuji dengan 19 vektor resmi BIP-340. |
| `nostr.py` | Bangun event NIP-01 (id = sha256 dari serialisasi kanonis), tanda tangani, publish via websocket, baca balasan `["OK", id, true/false]`. Termasuk encode `npub` (bech32, NIP-19). |
| `config.py` | TOML + env override. Kunci Nostr HANYA dari env `SATSWATCH_NOSTR_KEY` — tidak pernah ditulis ke file. |

## Menentukan arah transaksi

Dari objek transaksi Esplora (`vin[].prevout` + `vout[]`):

- `received` = jumlah output ke alamat yang dipantau.
- `sent` = jumlah input dari alamat yang dipantau.
- `net = received - sent`. Net > 0 → diterima; net < 0 → dikirim;
  net = 0 → transaksi ke diri sendiri (dicatat, tidak diumumkan);
  tidak ada input/output yang menyentuh alamat → diabaikan.

Konfirmasi = `tip_height - block_height + 1` (0 kalau belum confirm).

## Format alert

```
+0.00210000 BTC received — 3 confirmations — bc1qdonations… — txid:<txid>
-0.00100000 BTC sent — unconfirmed — bc1qdonations… — txid:<txid>
```

Event Nostr memakai tag `["t", "satswatch"]`, `["x", txid]`,
`["a", address]` supaya bisa dicari/filter oleh client Nostr.

## Keamanan

- **Watch-only**: tidak ada satu baris kode pun yang memegang private
  key Bitcoin, membuat transaksi, atau menandatangani transaksi Bitcoin.
- Kunci Nostr hanya menandatangani pengumuman; kalaupun bocor, yang
  bisa dilakukan penyerang hanyalah memposting atas nama identitas itu.
- State lokal (SQLite) tidak pernah diunggah ke mana pun.
- Tidak ada telemetri, tidak ada panggilan ke server SatsWatch (tidak
  ada server SatsWatch).

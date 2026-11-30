# BUILD NOTES — SatsWatch v0.1.0

Dibangun: 30 Nov 2026. Lokasi: `~/workspace/hackathon-ori-20261130/opensats-q1/satswatch/`
Status: **SELESAI — 52/52 test PASS.** Repo lokal saja, BELUM di-push ke GitHub
(push publik butuh persetujuan Gahah).

## Yang sudah jalan

- **Core watcher lengkap**: `mempool.py` (client Esplora-compatible dengan
  retry + backoff untuk 429/5xx, paginasi `txs/chain`), `state.py` (SQLite:
  alamat pantauan, tx terlihat, tip height), `watcher.py` (deteksi tx baru,
  hitung arah + jumlah + konfirmasi, anti-duplikat, alert teks manusia),
  `schnorr.py` (BIP-340 murni Python), `nostr.py` (bangun + tanda tangani
  event NIP-01, publish ke relay via websocket, encode `npub` bech32),
  `config.py` (TOML + env override; kunci Nostr TIDAK PERNAH ditulis ke file),
  `__main__.py` (CLI: `add/remove/list/status/once/run/init`).
- **Schnorr terverifikasi vektor resmi**: 19 vektor BIP-340 dari
  `bitcoin/bips` (diunduh 30 Nov 2026, disimpan di
  `tests/fixtures/bip340-vectors.csv`) — sign + verify semua cocok.
- **Test: 52/52 PASS** (`pytest tests/ -q`, Python 3.12, ~6 detik):
  Schnorr 22, Nostr 9 (termasuk publish OK/reject/error dengan websocket
  palsu), Watcher 9, Mempool 7, State+Config 5.
- **Smoke test end-to-end** (server Esplora palsu lokal `/tmp/fake-esplora.py`):
  `add` → `once --dry-run` mendeteksi 2 tx dengan benar
  (`-0.00100000 BTC sent — unconfirmed`, `+0.00210000 BTC received —
  3 confirmations`) → run kedua `no new transactions` (dedup jalan) →
  `status` benar. Console script `satswatch` terinstall (`pip install -e .`)
  dan `--version`/`list` jalan.
- **Docs**: README, `docs/SETUP.md` (termasuk contoh systemd),
  `docs/HOW-IT-WORKS.md`, `examples/satswatch.toml`, LICENSE MIT.

## Cara run / test

```bash
cd ~/workspace/hackathon-ori-20261130/opensats-q1/satswatch
source .venv/bin/activate        # venv sudah berisi requests, websocket-client, pytest
python -m pytest tests/ -q       # 52 passed
satswatch add bc1q... --label donations
SATSWATCH_NOSTR_KEY=<hex 64 char> satswatch once
satswatch run                    # daemon, poll tiap 60 detik
```

## Yang BELUM / batasan yang diketahui

1. **Cek live ke mempool.space dari VM ini TIDAK BISA** — `mempool.space`
   timeout lewat egress proxy VM (read timeout 15 detik, retry 4x tetap
   gagal); `blockstream.info` mengembalikan 429 (rate limit IP egress
   bersama). Ini batasan jaringan VM, BUKAN bug kode: semua logika
   terverifikasi lewat mock + server Esplora palsu lokal, dan CLI gagal
   dengan anggun (warning log, exit 0, tidak crash). **Sebelum demo/apply,
   jalankan `satswatch once` sekali dari jaringan normal** (laptop/HP
   Gahah atau node Esplora lokal) untuk membuktikan jalur live.
2. **Publish Nostr live belum dicoba** — tidak ada kunci Nostr yang dibuat
   (sesuai aturan: identitas Nostr dibuat hanya dengan persetujuan Gahah).
   Jalur publish teruji unit-test (OK/reject/error), tapi belum ada event
   nyata yang terkirim ke relay publik.
3. **Belum ada**: watch xpub, alert milestone konfirmasi (mis. re-announce
   di 6 konfirmasi), webhook/RSS, Docker image, systemd unit terinstall.
   Semua ada di roadmap README.
4. **Belum di-push ke GitHub** — repo lokal saja. Saat Gahah setuju:
   `git init && git add . && git commit && gh repo create ixuxoinzo/satswatch
   --public --source=. --push` (butuh `gh auth` / konektor GitHub).
   Perhatian: `.venv/` (34 MB) dan `*.db` sudah di-`.gitignore`.

## Keputusan desain yang penting

- Kunci Nostr HANYA dari env `SATSWATCH_NOSTR_KEY`; `save_config` tidak
  pernah menulisnya ke file (ada test yang memastikan).
- Tidak ada validasi format alamat di `add` — API Esplora yang menolak
  alamat invalid (400). Sengaja, supaya tidak ada logika validasi yang
  bisa salah menolak alamat valid (bech32/taproot/base58).
- Transaksi net-nol (ke diri sendiri) dicatat tapi tidak diumumkan.
- Daemon tidak pernah mati karena satu alamat/API gagal (try/except per
  alamat + per putaran).

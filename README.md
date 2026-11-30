# SatsWatch

Watch-only Bitcoin address monitor with Nostr alerts. A small Python daemon
that watches a list of Bitcoin addresses and publishes a human-readable
[Nostr](https://nostr.com/) note (NIP-01, kind 1) whenever an address
receives or sends — **without ever touching a Bitcoin private key**.

```
+0.00210000 BTC received — 3 confirmations — bc1qdonations… — txid:abc123…
```

Built as Proof of Work for an [OpenSats](https://opensats.org/) general
grant application (Q1 2027 window). Free and open source (MIT).

## Why

People who keep Bitcoin in cold storage or receive donations to a fixed
address have no simple, free way to know when something arrives — without
running a full node, without a custodial app, and without exposing a
private key to a third-party service. SatsWatch is the missing bridge
between on-chain Bitcoin events and Nostr.

## Features

- **Watch-only by design.** The program has no code that holds, creates,
  or uses a Bitcoin private key. Ever.
- **Free data source.** Polls the public mempool.space API (no API key);
  any Esplora-compatible endpoint works, including a local node.
- **Nostr-native alerts.** Signs NIP-01 events with BIP-340 Schnorr
  (pure-Python implementation, verified against the official BIP-340 test
  vectors) and publishes them to relays of your choice.
- **No duplicates.** Seen transactions are recorded in local SQLite;
  a restart never re-announces old activity.
- **Confirmation tracking.** Unconfirmed → confirmed transitions are
  followed; stored confirmation counts keep updating.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Watch an address (donation address, cold storage, ...)
satswatch add bc1qxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx --label donations

# One check (prints alerts; publishes to Nostr if a key is configured)
satswatch once

# Run the daemon (polls every 60s by default)
satswatch run
```

Enable Nostr publishing by setting a secret key (hex, 64 chars) in the
environment — generate one with any standard tool, e.g.
`openssl rand -hex 32`, and keep it secret. The key only signs
announcements; it never touches Bitcoin funds.

```bash
export SATSWATCH_NOSTR_KEY=0123456789abcdef...
satswatch status   # shows your npub identity
```

See [docs/SETUP.md](docs/SETUP.md) for the full guide and
[docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) for the internals.

## Configuration

`satswatch init` writes an example config to
`~/.config/satswatch/config.toml` (see
[examples/satswatch.toml](examples/satswatch.toml)):

```toml
esplora_url = "https://mempool.space/api"
poll_interval = 60.0
relays = ["wss://relay.damus.io", "wss://nos.lol", "wss://relay.primal.net"]
announce_unconfirmed = true
data_dir = "~/.local/share/satswatch"
```

## Commands

| Command | What it does |
| --- | --- |
| `satswatch add <address> [--label]` | Watch an address |
| `satswatch remove <address>` | Stop watching (also drops its history) |
| `satswatch list` | List watched addresses |
| `satswatch status` | Addresses, seen/announced counts, npub |
| `satswatch once [--dry-run]` | Single check; `--dry-run` detects only |
| `satswatch run [--interval S]` | Daemon loop (Ctrl-C to stop) |
| `satswatch init` | Write an example config file |

## Development

```bash
pip install -e ".[dev]"
python -m pytest tests/ -q   # 50 tests, incl. all 19 BIP-340 vectors
```

## Roadmap

- Watch xpubs (derive addresses, no private key involved)
- Confirmation-milestone alerts (e.g. re-announce at 6 confirmations)
- Optional webhook / RSS output next to Nostr
- systemd unit + Docker image

## License

MIT — see [LICENSE](LICENSE).

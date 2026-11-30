"""SatsWatch — watch-only Bitcoin address monitor with Nostr alerts.

Usage:
    python -m satswatch add <address> [--label TEXT]
    python -m satswatch remove <address>
    python -m satswatch list
    python -m satswatch once [--dry-run]     # single check, no daemon
    python -m satswatch run [--interval S]   # daemon loop
    python -m satswatch status               # watched addresses + state

The Nostr secret key (hex, 64 chars) comes from the SATSWATCH_NOSTR_KEY
environment variable. Without it, alerts are printed but not published.
Generate a key with any standard tool (e.g. ``openssl rand -hex 32``)
and keep it secret — it only signs announcements, it never touches
Bitcoin funds. SatsWatch never asks for, stores, or uses a Bitcoin
private key.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from . import __version__
from .config import DEFAULT_CONFIG_PATH, load_config, save_config
from .mempool import MempoolClient
from .nostr import pubkey_to_npub
from .schnorr import pubkey_from_secret
from .state import State
from .watcher import Watcher

log = logging.getLogger("satswatch")


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _build_watcher(cfg, state: State) -> Watcher:
    client = MempoolClient(base_url=cfg.esplora_url)
    return Watcher(
        client=client,
        state=state,
        relays=cfg.relays,
        seckey_hex=cfg.nostr_key_hex,
        announce_unconfirmed=cfg.announce_unconfirmed,
    )


def cmd_add(args, cfg) -> int:
    state = State(cfg.db_path)
    try:
        if state.add_address(args.address, args.label or ""):
            print(f"watching {args.address}" + (f" ({args.label})" if args.label else ""))
        else:
            print(f"already watching {args.address}")
        return 0
    finally:
        state.close()


def cmd_remove(args, cfg) -> int:
    state = State(cfg.db_path)
    try:
        if state.remove_address(args.address):
            print(f"stopped watching {args.address}")
        else:
            print(f"not watched: {args.address}")
        return 0
    finally:
        state.close()


def cmd_list(args, cfg) -> int:
    state = State(cfg.db_path)
    try:
        entries = state.list_addresses()
        if not entries:
            print("no watched addresses — add one with: satswatch add <address>")
            return 0
        for entry in entries:
            label = f"  [{entry['label']}]" if entry["label"] else ""
            print(f"{entry['address']}{label}")
        return 0
    finally:
        state.close()


def cmd_status(args, cfg) -> int:
    state = State(cfg.db_path)
    try:
        entries = state.list_addresses()
        tip = state.get_meta("tip_height")
        print(f"watched addresses: {len(entries)}")
        for entry in entries:
            seen = state.get_seen(entry["address"], limit=100)
            announced = sum(1 for s in seen if s["announced"])
            print(f"  {entry['address']}: {len(seen)} txs seen, {announced} announced")
        print(f"last tip height: {tip or 'unknown'}")
        if cfg.nostr_key_hex:
            pub = pubkey_from_secret(bytes.fromhex(cfg.nostr_key_hex)).hex()
            print(f"nostr identity: {pubkey_to_npub(pub)}")
        else:
            print("nostr identity: not configured (set SATSWATCH_NOSTR_KEY)")
        print(f"relays: {', '.join(cfg.relays)}")
        print(f"esplora: {cfg.esplora_url}")
        return 0
    finally:
        state.close()


def cmd_once(args, cfg) -> int:
    state = State(cfg.db_path)
    try:
        watcher = _build_watcher(cfg, state)
        if args.dry_run:
            watcher.relays = []
            watcher.seckey_hex = None
        alerts = watcher.check_once()
        if not alerts:
            print("no new transactions")
        for alert in alerts:
            print(alert["text"])
            for relay, result in alert["published"].items():
                print(f"  -> {relay}: {result}")
        return 0
    finally:
        state.close()


def cmd_run(args, cfg) -> int:
    state = State(cfg.db_path)
    try:
        watcher = _build_watcher(cfg, state)
        watcher.run_forever(poll_interval=args.interval or cfg.poll_interval)
        return 0
    finally:
        state.close()


def cmd_init(args, cfg) -> int:
    path = save_config(cfg)
    print(f"wrote example config to {path}")
    print("edit it, then set SATSWATCH_NOSTR_KEY to enable Nostr publishing")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="satswatch",
        description="Watch-only Bitcoin address monitor with Nostr alerts.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", default=None, help="path to config.toml")
    parser.add_argument("--data-dir", default=None, help="override data directory")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add", help="watch a Bitcoin address")
    p.add_argument("address")
    p.add_argument("--label", default="")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("remove", help="stop watching an address")
    p.add_argument("address")
    p.set_defaults(func=cmd_remove)

    p = sub.add_parser("list", help="list watched addresses")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("status", help="show watcher state")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("once", help="check once, then exit")
    p.add_argument("--dry-run", action="store_true",
                   help="detect only, do not publish to Nostr")
    p.set_defaults(func=cmd_once)

    p = sub.add_parser("run", help="run the daemon loop")
    p.add_argument("--interval", type=float, default=None,
                   help="poll interval in seconds (default from config)")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("init", help="write an example config file")
    p.set_defaults(func=cmd_init)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    cfg = load_config(args.config)
    if args.data_dir:
        from pathlib import Path

        cfg.data_dir = Path(args.data_dir).expanduser()
    if os.environ.get("SATSWATCH_NOSTR_KEY", "").strip():
        cfg.nostr_key_hex = os.environ["SATSWATCH_NOSTR_KEY"].strip()
    return args.func(args, cfg)


if __name__ == "__main__":
    sys.exit(main())

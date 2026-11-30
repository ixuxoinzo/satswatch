"""Persistent local state (SQLite): watched addresses, seen transactions,
and the last chain tip height. Everything stays on disk, nothing leaves
the machine except the Nostr announcements the user explicitly enables.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS watched_addresses (
    address TEXT PRIMARY KEY,
    label TEXT NOT NULL DEFAULT '',
    added_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS seen_txs (
    txid TEXT NOT NULL,
    address TEXT NOT NULL,
    direction TEXT NOT NULL,
    amount_sats INTEGER NOT NULL,
    confirmations INTEGER NOT NULL DEFAULT 0,
    announced INTEGER NOT NULL DEFAULT 0,
    first_seen INTEGER NOT NULL,
    PRIMARY KEY (txid, address)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class State:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # -- watched addresses ---------------------------------------------------
    def add_address(self, address: str, label: str = "") -> bool:
        """Return True if newly added, False if it was already watched."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO watched_addresses (address, label, added_at)"
            " VALUES (?, ?, ?)",
            (address, label, int(time.time())),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def remove_address(self, address: str) -> bool:
        cur = self.conn.execute(
            "DELETE FROM watched_addresses WHERE address = ?", (address,)
        )
        self.conn.execute(
            "DELETE FROM seen_txs WHERE address = ?", (address,)
        )
        self.conn.commit()
        return cur.rowcount == 1

    def list_addresses(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT address, label, added_at FROM watched_addresses"
            " ORDER BY added_at"
        ).fetchall()
        return [dict(r) for r in rows]

    def is_watched(self, address: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM watched_addresses WHERE address = ?", (address,)
        ).fetchone()
        return row is not None

    # -- seen transactions ---------------------------------------------------
    def is_seen(self, txid: str, address: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM seen_txs WHERE txid = ? AND address = ?",
            (txid, address),
        ).fetchone()
        return row is not None

    def mark_seen(
        self,
        txid: str,
        address: str,
        direction: str,
        amount_sats: int,
        confirmations: int,
        announced: bool = False,
    ) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO seen_txs"
            " (txid, address, direction, amount_sats, confirmations,"
            "  announced, first_seen) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                txid,
                address,
                direction,
                amount_sats,
                confirmations,
                1 if announced else 0,
                int(time.time()),
            ),
        )
        self.conn.commit()

    def mark_announced(self, txid: str, address: str) -> None:
        self.conn.execute(
            "UPDATE seen_txs SET announced = 1 WHERE txid = ? AND address = ?",
            (txid, address),
        )
        self.conn.commit()

    def update_confirmations(self, txid: str, address: str, confirmations: int) -> None:
        self.conn.execute(
            "UPDATE seen_txs SET confirmations = ? WHERE txid = ? AND address = ?",
            (confirmations, txid, address),
        )
        self.conn.commit()

    def get_seen(self, address: str | None = None, limit: int = 50) -> list[dict]:
        if address:
            rows = self.conn.execute(
                "SELECT * FROM seen_txs WHERE address = ?"
                " ORDER BY first_seen DESC LIMIT ?",
                (address, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM seen_txs ORDER BY first_seen DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # -- meta ----------------------------------------------------------------
    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

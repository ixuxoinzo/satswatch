"""Watcher: poll watched addresses, detect new transactions, build human
readable alerts and (optionally) publish them to Nostr.

A transaction is "new" the first time its txid is seen for a watched
address. Direction and amounts are computed from the transaction's
inputs/outputs (Esplora/mempool.space tx objects carry ``prevout`` on
each vin). A net-zero transaction (e.g. a self-consolidation) is recorded
but not announced.
"""

from __future__ import annotations

import logging
import time

from .mempool import MempoolClient
from .nostr import build_event, publish_event
from .state import State

log = logging.getLogger("satswatch.watcher")


def format_btc(sats: int) -> str:
    """Format satoshis as BTC with 8 decimals, e.g. 210000 -> '0.00210000'."""
    sign = "-" if sats < 0 else ""
    return f"{sign}{abs(sats) / 100_000_000:.8f}"


def analyze_tx(tx: dict, address: str) -> dict:
    """Compute what a transaction means for one watched address.

    Returns ``{"direction": "received"|"sent"|"self"|"unrelated",
    "amount_sats": int, "confirmations": int}`` where amount is the NET
    change for the address (positive = received). ``confirmations`` is
    relative to ``tip_height`` when given, else -1 for unconfirmed and
    the raw block height otherwise (caller overrides with tip height).
    """
    received = 0
    for vout in tx.get("vout", []):
        if vout.get("scriptpubkey_address") == address:
            received += vout.get("value", 0)
    sent = 0
    for vin in tx.get("vin", []):
        prevout = vin.get("prevout") or {}
        if prevout.get("scriptpubkey_address") == address:
            sent += prevout.get("value", 0)
    net = received - sent
    if received == 0 and sent == 0:
        direction = "unrelated"
    elif net > 0:
        direction = "received"
    elif net < 0:
        direction = "sent"
    else:
        direction = "self"
    status = tx.get("status", {})
    confirmed = bool(status.get("confirmed"))
    block_height = status.get("block_height")
    return {
        "direction": direction,
        "amount_sats": net,
        "received_sats": received,
        "sent_sats": sent,
        "confirmed": confirmed,
        "block_height": block_height,
    }


def confirmations_for(tx_info: dict, tip_height: int | None) -> int:
    """Confirmations for a tx: 0 if unconfirmed, else tip - height + 1."""
    if not tx_info["confirmed"]:
        return 0
    if tip_height is None or tx_info["block_height"] is None:
        return 1
    return max(1, tip_height - tx_info["block_height"] + 1)


def alert_text(address: str, txid: str, tx_info: dict, confirmations: int) -> str:
    """Human-readable one-line alert, e.g. ``+0.00210000 BTC received``."""
    direction = tx_info["direction"]
    amount = tx_info["amount_sats"]
    if direction == "received":
        head = f"+{format_btc(amount)} BTC received"
    elif direction == "sent":
        head = f"-{format_btc(abs(amount))} BTC sent"
    else:  # pragma: no cover - self/unrelated are not announced
        head = f"{format_btc(amount)} BTC moved"
    conf = (
        "unconfirmed"
        if confirmations == 0
        else f"{confirmations} confirmation{'s' if confirmations != 1 else ''}"
    )
    return f"{head} — {conf} — {address[:12]}… — txid:{txid}"


class Watcher:
    def __init__(
        self,
        client: MempoolClient,
        state: State,
        relays: list[str] | None = None,
        seckey_hex: str | None = None,
        announce_unconfirmed: bool = True,
    ) -> None:
        self.client = client
        self.state = state
        self.relays = relays or []
        self.seckey_hex = seckey_hex
        self.announce_unconfirmed = announce_unconfirmed

    # -- one check -----------------------------------------------------------
    def check_once(self) -> list[dict]:
        """Check all watched addresses once. Returns the new alerts found.

        Each alert: ``{"address", "txid", "direction", "amount_sats",
        "confirmations", "text", "published": {relay: result}}``.
        """
        alerts: list[dict] = []
        try:
            tip_height = self.client.get_tip_height()
        except Exception as exc:  # noqa: BLE001 - keep polling next round
            log.warning("could not fetch tip height: %s", exc)
            tip_height = None
        if tip_height is not None:
            self.state.set_meta("tip_height", str(tip_height))

        for entry in self.state.list_addresses():
            address = entry["address"]
            try:
                txs = self.client.get_address_txs(address)
            except Exception as exc:  # noqa: BLE001 - one bad address
                log.warning("could not fetch txs for %s: %s", address, exc)
                continue
            for tx in txs:
                txid = tx["txid"]
                info = analyze_tx(tx, address)
                if info["direction"] == "unrelated":
                    continue
                confirmations = confirmations_for(info, tip_height)
                if self.state.is_seen(txid, address):
                    self.state.update_confirmations(txid, address, confirmations)
                    continue
                self.state.mark_seen(
                    txid, address, info["direction"], info["amount_sats"],
                    confirmations, announced=False,
                )
                if info["direction"] == "self":
                    continue  # recorded, not announced
                if confirmations == 0 and not self.announce_unconfirmed:
                    continue
                text = alert_text(address, txid, info, confirmations)
                published = self._publish(text, address, txid)
                if published:
                    self.state.mark_announced(txid, address)
                alerts.append(
                    {
                        "address": address,
                        "txid": txid,
                        "direction": info["direction"],
                        "amount_sats": info["amount_sats"],
                        "confirmations": confirmations,
                        "text": text,
                        "published": published,
                    }
                )
                log.info(text)
        return alerts

    def _publish(self, text: str, address: str, txid: str) -> dict[str, str]:
        if not self.relays or not self.seckey_hex:
            return {}
        tags = [["t", "satswatch"], ["x", txid], ["a", address]]
        try:
            event = build_event(self.seckey_hex, text, kind=1, tags=tags)
        except Exception as exc:  # noqa: BLE001 - bad key must not crash loop
            log.error("could not sign Nostr event: %s", exc)
            return {"": f"error: {exc}"}
        return publish_event(event, self.relays)

    # -- daemon loop ---------------------------------------------------------
    def run_forever(self, poll_interval: float = 60.0) -> None:
        log.info("SatsWatch daemon started (poll every %.0fs)", poll_interval)
        try:
            while True:
                try:
                    alerts = self.check_once()
                    for alert in alerts:
                        log.info("ALERT %s", alert["text"])
                except Exception as exc:  # noqa: BLE001 - daemon must survive
                    log.error("check failed: %s", exc)
                time.sleep(poll_interval)
        except KeyboardInterrupt:
            log.info("SatsWatch daemon stopped")

"""Nostr (NIP-01) events: build, sign (BIP-340) and publish to relays.

No private key is ever generated here — the caller supplies a 32-byte
hex secret key (from the ``SATSWATCH_NOSTR_KEY`` environment variable or
the config file). The key only signs *announcements*; it never touches
Bitcoin funds.
"""

from __future__ import annotations

import hashlib
import json
import time

from .schnorr import pubkey_from_secret, sign, verify

# ---------------------------------------------------------------------------
# bech32 (BIP-173) — only what NIP-19 needs: npub encoding of a pubkey.
# ---------------------------------------------------------------------------

_BECH32_ALPHABET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _bech32_polymod(values: list[int]) -> int:
    chk = 1
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    for v in values:
        b = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            chk ^= gen[i] if ((b >> i) & 1) else 0
    return chk


def _bech32_hrp_expand(hrp: str) -> list[int]:
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _bech32_create_checksum(hrp: str, data: list[int]) -> list[int]:
    values = _bech32_hrp_expand(hrp) + data
    polymod = _bech32_polymod(values + [0, 0, 0, 0, 0, 0]) ^ 1
    return [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]


def _convertbits(data: bytes, frombits: int, tobits: int, pad: bool = True):
    acc = 0
    bits = 0
    ret = []
    maxv = (1 << tobits) - 1
    for b in data:
        acc = (acc << frombits) | b
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad and bits:
        ret.append((acc << (tobits - bits)) & maxv)
    return ret


def pubkey_to_npub(pubkey_hex: str) -> str:
    """Encode a 32-byte hex public key as an ``npub1...`` string (NIP-19)."""
    raw = bytes.fromhex(pubkey_hex)
    if len(raw) != 32:
        raise ValueError("pubkey must be 32 bytes")
    data = _convertbits(raw, 8, 5)
    combined = data + _bech32_create_checksum("npub", data)
    return "npub1" + "".join(_BECH32_ALPHABET[d] for d in combined)


# ---------------------------------------------------------------------------
# NIP-01 events
# ---------------------------------------------------------------------------


def event_id(pubkey_hex: str, created_at: int, kind: int, tags: list, content: str) -> str:
    """Compute the NIP-01 event id (sha256 of the canonical serialisation)."""
    payload = [0, pubkey_hex, created_at, kind, tags, content]
    serialized = json.dumps(
        payload, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def build_event(
    seckey_hex: str,
    content: str,
    kind: int = 1,
    tags: list | None = None,
    created_at: int | None = None,
) -> dict:
    """Build and BIP-340-sign a Nostr event. Returns the event dict."""
    seckey = bytes.fromhex(seckey_hex)
    if len(seckey) != 32:
        raise ValueError("secret key must be 32 bytes (64 hex chars)")
    pubkey_hex = pubkey_from_secret(seckey).hex()
    created_at = created_at if created_at is not None else int(time.time())
    tags = tags if tags is not None else []
    event_id_hex = event_id(pubkey_hex, created_at, kind, tags, content)
    signature = sign(bytes.fromhex(event_id_hex), seckey).hex()
    return {
        "id": event_id_hex,
        "pubkey": pubkey_hex,
        "created_at": created_at,
        "kind": kind,
        "tags": tags,
        "content": content,
        "sig": signature,
    }


def verify_event(event: dict) -> bool:
    """Recompute the id and verify the signature of a Nostr event."""
    try:
        expected_id = event_id(
            event["pubkey"],
            event["created_at"],
            event["kind"],
            event["tags"],
            event["content"],
        )
        if expected_id != event["id"]:
            return False
        return verify(
            bytes.fromhex(event["id"]),
            bytes.fromhex(event["pubkey"]),
            bytes.fromhex(event["sig"]),
        )
    except (KeyError, ValueError, TypeError):
        return False


def publish_event(event: dict, relays: list[str], timeout: float = 10.0) -> dict[str, str]:
    """Publish an event to each relay. Returns ``{relay_url: result}``.

    Result is ``"ok"``, ``"rejected: <relay message>"``, or
    ``"error: <detail>"``. Import of ``websocket`` is deferred so the
    rest of the package works without the optional dependency.
    """
    import websocket  # websocket-client

    results: dict[str, str] = {}
    message = json.dumps(["EVENT", event])
    for relay in relays:
        try:
            ws = websocket.create_connection(relay, timeout=timeout)
            try:
                ws.send(message)
                ws.settimeout(timeout)
                raw = ws.recv()
                try:
                    reply = json.loads(raw)
                except json.JSONDecodeError:
                    results[relay] = f"error: non-JSON reply: {raw[:100]!r}"
                    continue
                if (
                    isinstance(reply, list)
                    and len(reply) >= 3
                    and reply[0] == "OK"
                    and reply[1] == event["id"]
                ):
                    if reply[2] is True:
                        results[relay] = "ok"
                    else:
                        results[relay] = "rejected: " + str(
                            reply[3] if len(reply) > 3 else ""
                        )
                else:
                    results[relay] = f"error: unexpected reply: {raw[:120]!r}"
            finally:
                ws.close()
        except Exception as exc:  # noqa: BLE001 - report per-relay failure
            results[relay] = f"error: {exc}"
    return results

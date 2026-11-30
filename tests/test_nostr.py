"""Nostr event tests: id computation, signing, verification, npub encoding."""

import hashlib
import json

from satswatch.nostr import (
    build_event,
    event_id,
    pubkey_to_npub,
    verify_event,
)
from satswatch.schnorr import pubkey_from_secret

SECKEY = "11" * 32
PUBKEY = pubkey_from_secret(bytes.fromhex(SECKEY)).hex()


def test_event_id_matches_manual_computation():
    eid = event_id(PUBKEY, 1700000000, 1, [], "hello nostr")
    expected = hashlib.sha256(
        json.dumps(
            [0, PUBKEY, 1700000000, 1, [], "hello nostr"],
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    assert eid == expected


def test_build_event_verifies():
    event = build_event(SECKEY, "SatsWatch test", created_at=1700000000)
    assert event["pubkey"] == PUBKEY
    assert event["kind"] == 1
    assert verify_event(event) is True


def test_build_event_with_tags_and_kind():
    event = build_event(
        SECKEY, "alert", kind=1,
        tags=[["t", "satswatch"], ["x", "abc123"]],
        created_at=1700000001,
    )
    assert event["tags"] == [["t", "satswatch"], ["x", "abc123"]]
    assert verify_event(event) is True


def test_verify_event_rejects_tampered_content():
    event = build_event(SECKEY, "original", created_at=1700000000)
    event["content"] = "tampered"
    assert verify_event(event) is False


def test_verify_event_rejects_bad_sig():
    event = build_event(SECKEY, "original", created_at=1700000000)
    event["sig"] = "00" * 64
    assert verify_event(event) is False


def test_npub_format_and_roundtrip():
    npub = pubkey_to_npub(PUBKEY)
    assert npub.startswith("npub1")
    assert len(npub) == 63  # "npub1" + 52 data chars + 6 checksum chars

    # Independent bech32 decode: convert 5-bit groups back to bytes and
    # verify the checksum polymod equals 1.
    alphabet = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    data = [alphabet.index(c) for c in npub[5:]]
    assert len(data) == 58
    hrp = "npub"
    values = [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp] + data
    chk = 1
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    for v in values:
        b = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            chk ^= gen[i] if ((b >> i) & 1) else 0
    assert chk == 1
    # 5-bit -> 8-bit payload (first 52 groups), must equal the pubkey.
    acc, bits, out = 0, 0, bytearray()
    for v in data[:52]:
        acc = (acc << 5) | v
        bits += 5
        while bits >= 8:
            bits -= 8
            out.append((acc >> bits) & 0xFF)
    assert bytes(out) == bytes.fromhex(PUBKEY)


def test_npub_rejects_bad_pubkey():
    import pytest

    with pytest.raises(ValueError):
        pubkey_to_npub("abcd")


def test_publish_event_ok_and_rejected(monkeypatch):
    import sys
    import types

    from satswatch.nostr import publish_event

    class FakeWS:
        def __init__(self, replies):
            self.replies = list(replies)
            self.sent = []
            self.closed = False

        def send(self, msg):
            self.sent.append(msg)

        def recv(self):
            return self.replies.pop(0)

        def settimeout(self, timeout):
            pass

        def close(self):
            self.closed = True

    event = build_event(SECKEY, "test", created_at=1700000000)
    ok_reply = f'["OK","{event["id"]}",true,""]'
    bad_reply = f'["OK","{event["id"]}",false,"blocked: spam"]'
    ws_ok = FakeWS([ok_reply])
    ws_bad = FakeWS([bad_reply])
    connections = iter([ws_ok, ws_bad])

    fake_ws = types.ModuleType("websocket")
    fake_ws.create_connection = lambda url, timeout=None: next(connections)
    monkeypatch.setitem(sys.modules, "websocket", fake_ws)

    results = publish_event(
        event, ["wss://relay-one.example", "wss://relay-two.example"]
    )
    assert results == {
        "wss://relay-one.example": "ok",
        "wss://relay-two.example": "rejected: blocked: spam",
    }
    assert json.loads(ws_ok.sent[0]) == ["EVENT", event]
    assert ws_ok.closed is True


def test_publish_event_connection_error(monkeypatch):
    import sys
    import types

    from satswatch.nostr import publish_event

    fake_ws = types.ModuleType("websocket")

    def boom(url, timeout=None):
        raise ConnectionError("unreachable")

    fake_ws.create_connection = boom
    monkeypatch.setitem(sys.modules, "websocket", fake_ws)

    event = build_event(SECKEY, "test", created_at=1700000000)
    results = publish_event(event, ["wss://relay-down.example"])
    assert results["wss://relay-down.example"].startswith("error:")

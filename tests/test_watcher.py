"""Watcher tests with a mocked Esplora client (no network)."""

import pytest

from satswatch.state import State
from satswatch.watcher import Watcher, analyze_tx, confirmations_for, format_btc

ADDR = "bc1qtestaddress0000000000000000000000000000"
OTHER = "bc1qotheraddress00000000000000000000000000"


def make_tx(txid, vouts=None, vins=None, confirmed=True, height=None):
    return {
        "txid": txid,
        "status": {"confirmed": confirmed, "block_height": height},
        "vout": vouts or [],
        "vin": vins or [],
    }


def vout(addr, value):
    return {"scriptpubkey_address": addr, "value": value}


def vin(addr, value):
    return {"prevout": {"scriptpubkey_address": addr, "value": value}}


class FakeClient:
    def __init__(self, txs_by_addr, tip_height=900_002):
        self.txs_by_addr = txs_by_addr
        self.tip_height = tip_height

    def get_tip_height(self):
        return self.tip_height

    def get_address_txs(self, address):
        return list(self.txs_by_addr.get(address, []))


@pytest.fixture
def state(tmp_path):
    st = State(tmp_path / "test.db")
    st.add_address(ADDR, "donations")
    yield st
    st.close()


def test_format_btc():
    assert format_btc(210_000) == "0.00210000"
    assert format_btc(-100_000) == "-0.00100000"
    assert format_btc(0) == "0.00000000"
    assert format_btc(100_000_000) == "1.00000000"


def test_analyze_received():
    tx = make_tx("tx1", vouts=[vout(ADDR, 210_000), vout(OTHER, 50_000)])
    info = analyze_tx(tx, ADDR)
    assert info["direction"] == "received"
    assert info["amount_sats"] == 210_000


def test_analyze_sent():
    tx = make_tx("tx2", vins=[vin(ADDR, 100_000)], vouts=[vout(OTHER, 90_000)])
    info = analyze_tx(tx, ADDR)
    assert info["direction"] == "sent"
    assert info["amount_sats"] == -100_000


def test_analyze_self_and_unrelated():
    tx = make_tx(
        "tx3",
        vins=[vin(ADDR, 100_000)],
        vouts=[vout(ADDR, 100_000)],  # net zero: consolidation to self
    )
    assert analyze_tx(tx, ADDR)["direction"] == "self"
    tx = make_tx("tx4", vouts=[vout(OTHER, 5_000)])
    assert analyze_tx(tx, ADDR)["direction"] == "unrelated"


def test_confirmations():
    assert confirmations_for({"confirmed": False, "block_height": None}, 900_002) == 0
    assert confirmations_for({"confirmed": True, "block_height": 900_000}, 900_002) == 3
    assert confirmations_for({"confirmed": True, "block_height": 900_002}, 900_002) == 1
    assert confirmations_for({"confirmed": True, "block_height": None}, 900_002) == 1


def test_check_once_detects_new_txs(state):
    txs = [
        make_tx("tx1", vouts=[vout(ADDR, 210_000)], height=900_000),
        make_tx("tx2", vins=[vin(ADDR, 100_000)], vouts=[vout(OTHER, 90_000)],
                confirmed=False),
        make_tx("tx3", vins=[vin(ADDR, 50_000)], vouts=[vout(ADDR, 50_000)],
                height=900_001),  # self: recorded, not announced
        make_tx("tx4", vouts=[vout(OTHER, 5_000)], height=900_001),  # unrelated
    ]
    watcher = Watcher(FakeClient({ADDR: txs}), state)
    alerts = watcher.check_once()
    assert len(alerts) == 2
    assert alerts[0]["direction"] == "received"
    assert alerts[0]["amount_sats"] == 210_000
    assert alerts[0]["confirmations"] == 3
    assert "+0.00210000 BTC received" in alerts[0]["text"]
    assert "3 confirmations" in alerts[0]["text"]
    assert alerts[1]["direction"] == "sent"
    assert "unconfirmed" in alerts[1]["text"]
    # Second run: nothing new, confirmations updated, no duplicates.
    alerts2 = watcher.check_once()
    assert alerts2 == []
    assert state.is_seen("tx3", ADDR) is True  # self tx recorded
    assert state.is_seen("tx4", ADDR) is False  # unrelated ignored


def test_check_once_publishes_to_nostr(state, monkeypatch):
    published = {}

    def fake_publish(event, relays):
        published["event"] = event
        published["relays"] = relays
        return {relays[0]: "ok"}

    monkeypatch.setattr("satswatch.watcher.publish_event", fake_publish)
    txs = [make_tx("tx1", vouts=[vout(ADDR, 210_000)], height=900_000)]
    watcher = Watcher(
        FakeClient({ADDR: txs}), state,
        relays=["wss://relay.example"], seckey_hex="11" * 32,
    )
    alerts = watcher.check_once()
    assert len(alerts) == 1
    assert alerts[0]["published"] == {"wss://relay.example": "ok"}
    assert published["event"]["content"] == alerts[0]["text"]
    assert ["t", "satswatch"] in published["event"]["tags"]
    assert state.get_seen(ADDR)[0]["announced"] == 1


def test_check_once_skips_unconfirmed_when_configured(state):
    txs = [make_tx("tx1", vins=[vin(ADDR, 100_000)], vouts=[vout(OTHER, 90_000)],
                   confirmed=False)]
    watcher = Watcher(FakeClient({ADDR: txs}), state, announce_unconfirmed=False)
    alerts = watcher.check_once()
    assert alerts == []
    # Still recorded as seen, so it will not alert later either.
    assert state.is_seen("tx1", ADDR) is True


def test_check_once_survives_client_failure(state, caplog):
    class BrokenClient:
        def get_tip_height(self):
            raise RuntimeError("network down")

        def get_address_txs(self, address):
            raise RuntimeError("network down")

    watcher = Watcher(BrokenClient(), state)
    alerts = watcher.check_once()
    assert alerts == []

"""Mempool/Esplora client tests with a fake HTTP session (no network)."""

import pytest
import requests

from satswatch.mempool import MempoolClient, MempoolError


class FakeResponse:
    def __init__(self, status_code, payload, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = "" if isinstance(payload, (dict, list)) else str(payload)

    def json(self):
        return self._payload


class FakeSession:
    """Returns canned responses in order, records requested URLs."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []
        self.headers = {}

    def get(self, url, timeout=None):
        self.urls.append(url)
        if not self.responses:
            raise AssertionError(f"unexpected GET {url}")
        resp = self.responses.pop(0)
        if isinstance(resp, Exception):
            raise resp
        return resp


def test_get_tip_height():
    client = MempoolClient(session=FakeSession([FakeResponse(200, 900_002)]))
    assert client.get_tip_height() == 900_002
    assert client.session.urls == ["https://mempool.space/api/blocks/tip/height"]


def test_retries_on_429_then_succeeds(monkeypatch):
    monkeypatch.setattr("satswatch.mempool.time.sleep", lambda s: None)
    client = MempoolClient(
        session=FakeSession([FakeResponse(429, {}), FakeResponse(200, 900_002)])
    )
    assert client.get_tip_height() == 900_002
    assert len(client.session.urls) == 2


def test_raises_after_retries_exhausted(monkeypatch):
    monkeypatch.setattr("satswatch.mempool.time.sleep", lambda s: None)
    client = MempoolClient(
        max_retries=1,
        session=FakeSession([FakeResponse(429, {}), FakeResponse(429, {})]),
    )
    with pytest.raises(MempoolError, match="429"):
        client.get_tip_height()


def test_raises_on_404():
    client = MempoolClient(session=FakeSession([FakeResponse(404, "not found")]))
    with pytest.raises(MempoolError, match="404"):
        client.get_address("bc1qinvalid")


def test_retries_on_connection_error(monkeypatch):
    monkeypatch.setattr("satswatch.mempool.time.sleep", lambda s: None)
    client = MempoolClient(
        session=FakeSession(
            [requests.ConnectionError("down"), FakeResponse(200, {"address": "x"})]
        )
    )
    assert client.get_address("bc1qtest") == {"address": "x"}


def test_get_address_txs_paginates():
    mempool = [{"txid": "mem1"}]
    page1 = [{"txid": f"tx{i}"} for i in range(25)]
    page2 = [{"txid": "tx25"}]
    client = MempoolClient(
        session=FakeSession(
            [
                FakeResponse(200, mempool),
                FakeResponse(200, page1),
                FakeResponse(200, page2),
            ]
        )
    )
    txs = client.get_address_txs("bc1qtest")
    assert [t["txid"] for t in txs] == ["mem1"] + [f"tx{i}" for i in range(25)] + ["tx25"]
    assert client.session.urls[-1].endswith("/address/bc1qtest/txs/chain/tx24")


def test_custom_base_url():
    client = MempoolClient(
        base_url="http://localhost:3000/api",
        session=FakeSession([FakeResponse(200, 123)]),
    )
    assert client.get_tip_height() == 123
    assert client.session.urls[0].startswith("http://localhost:3000/api/")

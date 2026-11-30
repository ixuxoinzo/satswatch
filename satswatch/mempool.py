"""Esplora-compatible Bitcoin API client (mempool.space / blockstream.info /
a local Esplora node). Read-only, no API key, no private keys.

Endpoints used (all GET):
- ``/api/blocks/tip/height`` — current chain tip height.
- ``/api/address/<address>`` — chain/mempool stats for an address.
- ``/api/address/<address>/txs`` — recent transactions (25 per page).
- ``/api/address/<address>/txs/chain[/<last_txid>]`` — confirmed txs, paged.
- ``/api/address/<address>/txs/mempool`` — unconfirmed txs.
"""

from __future__ import annotations

import time

import requests

DEFAULT_BASE_URL = "https://mempool.space/api"
MAX_PAGES = 40  # safety bound: 40 * 25 = 1000 txs per address per check


class MempoolError(Exception):
    """Raised when the Esplora API cannot be reached or returns an error."""


class MempoolClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 15.0,
        max_retries: int = 4,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = session or requests.Session()
        self.session.headers.update(
            {"User-Agent": "SatsWatch/0.1 (+https://github.com/ixuxoinzo/satswatch)"}
        )

    # -- low-level -----------------------------------------------------------
    def _get(self, path: str):
        url = f"{self.base_url}{path}"
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.session.get(url, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(2**attempt)
                    continue
                raise MempoolError(f"GET {url} failed: {exc}") from exc
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 500, 502, 503, 504):
                last_error = MempoolError(
                    f"GET {url} returned HTTP {resp.status_code}"
                )
                if attempt < self.max_retries:
                    retry_after = resp.headers.get("Retry-After")
                    wait = (
                        float(retry_after)
                        if retry_after and retry_after.isdigit()
                        else 2**attempt
                    )
                    time.sleep(min(wait, 30))
                    continue
                raise last_error
            raise MempoolError(
                f"GET {url} returned HTTP {resp.status_code}: "
                f"{resp.text[:200]}"
            )
        raise MempoolError(f"GET {url} failed: {last_error}")  # pragma: no cover

    # -- public API ----------------------------------------------------------
    def get_tip_height(self) -> int:
        return int(self._get("/blocks/tip/height"))

    def get_address(self, address: str) -> dict:
        return self._get(f"/address/{address}")

    def get_address_txs(self, address: str, max_pages: int = MAX_PAGES) -> list[dict]:
        """All recent transactions for an address, newest first.

        Combines the mempool (unconfirmed) list with paged confirmed
        history. Stops after ``max_pages`` confirmed pages.
        """
        txs: list[dict] = []
        try:
            txs.extend(self._get(f"/address/{address}/txs/mempool"))
        except MempoolError:
            # Mempool endpoint failure must not hide confirmed history.
            pass
        last_txid: str | None = None
        for _ in range(max_pages):
            path = f"/address/{address}/txs/chain"
            if last_txid:
                path += f"/{last_txid}"
            page = self._get(path)
            if not page:
                break
            txs.extend(page)
            if len(page) < 25:
                break
            last_txid = page[-1]["txid"]
        return txs

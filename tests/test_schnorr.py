"""BIP-340 Schnorr tests against the OFFICIAL test vectors.

Vectors copied verbatim from
https://github.com/bitcoin/bips/blob/master/bip-0340/test-vectors.csv
(stored locally in tests/fixtures/ so tests never need the network).

Rules per vector row:
- Rows with verification result TRUE: signing (secret key + aux_rand +
  message) must reproduce the listed signature, and verify() must be True.
- Rows with FALSE: verify() must be False (signature/pubkey tampered).
"""

import csv
from pathlib import Path

import pytest

from satswatch.schnorr import pubkey_from_secret, sign, verify

FIXTURES = Path(__file__).parent / "fixtures" / "bip340-vectors.csv"


def load_vectors():
    with open(FIXTURES, newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("row", load_vectors(), ids=lambda r: f"vector-{r['index']}")
def test_vector(row):
    seckey = bytes.fromhex(row["secret key"])
    pubkey = bytes.fromhex(row["public key"])
    aux = bytes.fromhex(row["aux_rand"])
    msg = bytes.fromhex(row["message"])
    sig = bytes.fromhex(row["signature"])
    expected = row["verification result"] == "TRUE"

    # Some rows (e.g. 4, 5) have no secret key: verification-only vectors.
    if row["secret key"]:
        seckey = bytes.fromhex(row["secret key"])
        # FALSE rows list tampered public keys; derivation only holds for TRUE.
        if expected:
            assert pubkey_from_secret(seckey) == pubkey
        if expected:
            assert sign(msg, seckey, aux) == sig
    assert verify(msg, pubkey, sig) is expected


def test_sign_rejects_bad_secret_key():
    with pytest.raises(ValueError):
        sign(b"msg", bytes(32))
    with pytest.raises(ValueError):
        sign(b"msg", bytes.fromhex("ff" * 32))


def test_verify_rejects_bad_lengths():
    assert verify(b"msg", b"short", b"x" * 64) is False
    assert verify(b"msg", b"x" * 32, b"short") is False


def test_sign_verify_roundtrip():
    seckey = bytes.fromhex("11" * 32)
    msg = b"SatsWatch test message"
    sig = sign(msg, seckey)
    assert verify(msg, pubkey_from_secret(seckey), sig) is True
    assert verify(b"tampered", pubkey_from_secret(seckey), sig) is False
    bad_sig = bytearray(sig)
    bad_sig[0] ^= 1
    assert verify(msg, pubkey_from_secret(seckey), bytes(bad_sig)) is False

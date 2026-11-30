"""BIP-340 Schnorr signatures over secp256k1 — pure Python, no dependencies.

Implementation follows the reference algorithm in BIP-340
(https://github.com/bitcoin/bips/blob/master/bip-0340.mediawiki).
Verified against the official BIP-340 test vectors in
``tests/fixtures/bip340-vectors.csv`` (see ``tests/test_schnorr.py``).

Only the x-coordinate of public keys is used (x-only pubkeys, 32 bytes),
as required by BIP-340. Secret keys are 32-byte big-endian integers in
``[1, n-1]``.
"""

from __future__ import annotations

import hashlib

# secp256k1 field prime and group order.
P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

# Generator point.
G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def bytes_from_int(x: int) -> bytes:
    return x.to_bytes(32, "big")


def int_from_bytes(b: bytes) -> int:
    return int.from_bytes(b, "big")


def tagged_hash(tag: str, msg: bytes) -> bytes:
    tag_hash = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(tag_hash + tag_hash + msg).digest()


def has_even_y(point: tuple[int, int]) -> bool:
    return point[1] % 2 == 0


def point_add(p1: tuple[int, int] | None, p2: tuple[int, int] | None):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and y1 != y2:
        return None
    if x1 == x2:
        lam = (3 * x1 * x1) * pow(2 * y1, P - 2, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, P - 2, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return (x3, (lam * (x1 - x3) - y1) % P)


def point_mul(point: tuple[int, int], scalar: int):
    result = None
    addend = point
    while scalar:
        if scalar & 1:
            result = point_add(result, addend)
        addend = point_add(addend, addend)
        scalar >>= 1
    return result


def lift_x(x: int):
    """Return the curve point with the given x-coordinate and even y."""
    if x >= P:
        return None
    y_sq = (pow(x, 3, P) + 7) % P
    y = pow(y_sq, (P + 1) // 4, P)
    if pow(y, 2, P) != y_sq:
        return None
    return (x, y if y % 2 == 0 else P - y)


def pubkey_from_secret(seckey: bytes) -> bytes:
    """Return the 32-byte x-only public key for a 32-byte secret key."""
    d = int_from_bytes(seckey)
    if not 1 <= d <= N - 1:
        raise ValueError("secret key must be in [1, n-1]")
    point = point_mul(G, d)
    if point is None:  # pragma: no cover - unreachable for valid d
        raise ValueError("invalid secret key")
    return bytes_from_int(point[0])


def sign(msg: bytes, seckey: bytes, aux_rand: bytes = bytes(32)) -> bytes:
    """Create a BIP-340 Schnorr signature (64 bytes) for ``msg``.

    ``aux_rand`` is 32 bytes of auxiliary randomness (BIP-340 recommends
    fresh randomness per signature; zeros are valid but deterministic).
    """
    if len(seckey) != 32:
        raise ValueError("secret key must be 32 bytes")
    if len(aux_rand) != 32:
        raise ValueError("aux_rand must be 32 bytes")
    d = int_from_bytes(seckey)
    if not 1 <= d <= N - 1:
        raise ValueError("secret key must be in [1, n-1]")
    pub = point_mul(G, d)
    if pub is None:  # pragma: no cover - unreachable for valid d
        raise ValueError("invalid secret key")
    if not has_even_y(pub):
        d = N - d
    t = int_from_bytes(tagged_hash("BIP0340/aux", aux_rand)) ^ d
    rand = tagged_hash(
        "BIP0340/nonce", bytes_from_int(t) + bytes_from_int(pub[0]) + msg
    )
    k = int_from_bytes(rand) % N
    if k == 0:
        raise RuntimeError("nonce is zero (retry with different aux_rand)")
    r_point = point_mul(G, k)
    assert r_point is not None
    if not has_even_y(r_point):
        k = N - k
    e = (
        int_from_bytes(
            tagged_hash(
                "BIP0340/challenge",
                bytes_from_int(r_point[0]) + bytes_from_int(pub[0]) + msg,
            )
        )
        % N
    )
    return bytes_from_int(r_point[0]) + bytes_from_int((k + e * d) % N)


def verify(msg: bytes, pubkey: bytes, sig: bytes) -> bool:
    """Verify a BIP-340 Schnorr signature. Returns False on any bad input."""
    if len(pubkey) != 32 or len(sig) != 64:
        return False
    point = lift_x(int_from_bytes(pubkey))
    if point is None:
        return False
    r = int_from_bytes(sig[0:32])
    s = int_from_bytes(sig[32:64])
    if r >= P or s >= N:
        return False
    e = (
        int_from_bytes(
            tagged_hash("BIP0340/challenge", sig[0:32] + pubkey + msg)
        )
        % N
    )
    r_point = point_add(point_mul(G, s), point_mul(point, N - e))
    if r_point is None:
        return False
    return has_even_y(r_point) and r_point[0] == r

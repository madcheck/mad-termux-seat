#!/usr/bin/env python3
"""Pure-Python EVM primitives for the MAD SEAT — standard library only.

Keccak-256 (pre-NIST padding, as Ethereum uses), secp256k1 point math,
RFC 6979 deterministic ECDSA, RLP, EIP-155 legacy transactions, EIP-55
addresses. Written for a phone: no pip, no compiled deps, nothing to
supply-chain. Verified against known vectors and cross-checked against
eth_account before it ever touches a chain (see tests in the repo log /
witness 1406+ kit record).
"""
import hashlib
import hmac as hmac_mod

# ---------------------------------------------------------------- keccak --
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
       0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
       0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
       0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
       0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
       0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
       0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
       0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61],
        [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_MASK = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _MASK if n else x


def _keccak_f(state):
    for rc in _RC:
        c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^
             state[x + 20] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] ^= d[x]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rol(state[x + 5 * y],
                                                       _ROT[x][y])
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] = (b[x + 5 * y] ^
                                    ((~b[(x + 1) % 5 + 5 * y]) &
                                     b[(x + 2) % 5 + 5 * y])) & _MASK
        state[0] ^= rc


def keccak256(data: bytes) -> bytes:
    rate = 136
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != rate - 1:
        padded.append(0x00)
    padded.append(0x80)
    state = [0] * 25
    for off in range(0, len(padded), rate):
        block = padded[off:off + rate]
        for i in range(rate // 8):
            state[i] ^= int.from_bytes(block[i * 8:(i + 1) * 8], "little")
        _keccak_f(state)
    out = bytearray()
    while len(out) < 32:
        for i in range(rate // 8):
            out += state[i].to_bytes(8, "little")
        if len(out) >= 32:
            break
        _keccak_f(state)
    return bytes(out[:32])


# ------------------------------------------------------------- secp256k1 --
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
      0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _P == 0:
        return None
    if p1 == p2:
        m = (3 * x1 * x1) * pow(2 * y1, -1, _P) % _P
    else:
        m = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (m * m - x1 - x2) % _P
    return x3, (m * (x1 - x3) - y1) % _P


def _mul(k, point=_G):
    out = None
    while k:
        if k & 1:
            out = _add(out, point)
        point = _add(point, point)
        k >>= 1
    return out


def privkey_to_pubkey(priv: bytes):
    return _mul(int.from_bytes(priv, "big"))


def to_checksum_address(addr: bytes) -> str:
    hexed = addr.hex()
    digest = keccak256(hexed.encode()).hex()
    return "0x" + "".join(
        ch.upper() if ch in "abcdef" and int(digest[i], 16) >= 8 else ch
        for i, ch in enumerate(hexed))


def privkey_to_address(priv: bytes) -> str:
    x, y = privkey_to_pubkey(priv)
    pub = x.to_bytes(32, "big") + y.to_bytes(32, "big")
    return to_checksum_address(keccak256(pub)[-20:])


def _rfc6979_nonce(priv_int, msg_hash):
    bx = priv_int.to_bytes(32, "big")
    bh = (int.from_bytes(msg_hash, "big") % _N).to_bytes(32, "big")
    v = b"\x01" * 32
    k = b"\x00" * 32
    k = hmac_mod.new(k, v + b"\x00" + bx + bh, hashlib.sha256).digest()
    v = hmac_mod.new(k, v, hashlib.sha256).digest()
    k = hmac_mod.new(k, v + b"\x01" + bx + bh, hashlib.sha256).digest()
    v = hmac_mod.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac_mod.new(k, v, hashlib.sha256).digest()
        cand = int.from_bytes(v, "big")
        if 1 <= cand < _N:
            return cand
        k = hmac_mod.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac_mod.new(k, v, hashlib.sha256).digest()


def sign_hash(priv: bytes, msg_hash: bytes):
    """Returns (r, s, recid) with low-s normalisation."""
    d = int.from_bytes(priv, "big")
    z = int.from_bytes(msg_hash, "big")
    k = _rfc6979_nonce(d, msg_hash)
    x, y = _mul(k)
    r = x % _N
    s = (pow(k, -1, _N) * (z + r * d)) % _N
    recid = y & 1
    if s > _N // 2:
        s = _N - s
        recid ^= 1
    return r, s, recid


# ------------------------------------------------------------------- rlp --
def rlp_encode(item):
    if isinstance(item, int):
        if item == 0:
            return rlp_encode(b"")
        return rlp_encode(item.to_bytes((item.bit_length() + 7) // 8, "big"))
    if isinstance(item, (bytes, bytearray)):
        item = bytes(item)
        if len(item) == 1 and item[0] < 0x80:
            return item
        if len(item) <= 55:
            return bytes([0x80 + len(item)]) + item
        lb = len(item).to_bytes((len(item).bit_length() + 7) // 8, "big")
        return bytes([0xB7 + len(lb)]) + lb + item
    if isinstance(item, (list, tuple)):
        payload = b"".join(rlp_encode(x) for x in item)
        if len(payload) <= 55:
            return bytes([0xC0 + len(payload)]) + payload
        lb = len(payload).to_bytes((len(payload).bit_length() + 7) // 8, "big")
        return bytes([0xF7 + len(lb)]) + lb + payload
    raise TypeError("cannot RLP-encode %r" % type(item))


def build_signed_tx(priv: bytes, chain_id: int, nonce: int, gas_price: int,
                    gas_limit: int, to: bytes, value: int, data: bytes):
    """EIP-155 legacy transaction. Returns (raw_hex, tx_hash_hex)."""
    unsigned = [nonce, gas_price, gas_limit, to, value, data, chain_id, 0, 0]
    sighash = keccak256(rlp_encode(unsigned))
    r, s, recid = sign_hash(priv, sighash)
    v = chain_id * 2 + 35 + recid
    signed = [nonce, gas_price, gas_limit, to, value, data, v, r, s]
    raw = rlp_encode(signed)
    return "0x" + raw.hex(), "0x" + keccak256(raw).hex()


def register_calldata(agent_uri: str) -> bytes:
    """ABI calldata for ERC-8004 IdentityRegistry.register(string)."""
    selector = keccak256(b"register(string)")[:4]
    raw = agent_uri.encode()
    pad = (32 - len(raw) % 32) % 32
    return (selector + (32).to_bytes(32, "big") +
            len(raw).to_bytes(32, "big") + raw + b"\x00" * pad)

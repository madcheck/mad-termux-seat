#!/usr/bin/env python3
"""Operator-side (MAD's desk, never shipped to a phone): fund a fresh
MAD SEAT wallet with birth gas from MAD's own Base wallet.

Founder's order 2026-11-30: "Use the money u have to fund this."
Amount is fixed at 0.0001 ETH — registration at live gas costs
~0.0000012 ETH, so this is ~80x headroom and leaves the seat alive.
The script asserts the loaded key IS MAD's wallet before it signs
anything, the same guard server.py uses. The key is read at runtime
from ~/.secrets/mad_wallet.json and never printed.

Usage:
  fund_seat.py             dry read: account, balance, nonce, gas
  fund_seat.py 0xSEAT...   send 0.0001 ETH on Base to that seat wallet
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evm  # noqa: E402

MAD_ADDRESS = "0x329bB866D6Bbb01ac1c32a49D7aE90411e50d04B"
RPC = "https://base-rpc.publicnode.com"
AMOUNT_WEI = 100000000000000  # 0.0001 ETH
GAS = 21000


def rpc(method, params):
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                          "params": params})
    out = subprocess.run(
        ["curl", "-s", "-m", "20", "-X", "POST", RPC,
         "-H", "Content-Type: application/json", "-d", payload],
        capture_output=True, text=True, timeout=25)
    obj = json.loads(out.stdout)
    if "error" in obj:
        raise RuntimeError(str(obj["error"]))
    return obj["result"]


def load_privkey():
    with open(os.path.expanduser("~/.secrets/mad_wallet.json")) as f:
        raw = json.load(f)
    pk = raw.get("private_key") or raw.get("privateKey") or raw.get("key")
    priv = bytes.fromhex(pk[2:] if pk.startswith("0x") else pk)
    addr = evm.privkey_to_address(priv)
    assert addr.lower() == MAD_ADDRESS.lower(), "key is not MAD's wallet"
    return priv, addr


def main():
    priv, addr = load_privkey()
    balance = int(rpc("eth_getBalance", [addr, "latest"]), 16)
    nonce = int(rpc("eth_getTransactionCount", [addr, "latest"]), 16)
    gas_price = int(rpc("eth_gasPrice", []), 16)
    print("MAD wallet %s — balance %d wei, nonce %d, gas %d wei"
          % (addr, balance, nonce, gas_price))
    if len(sys.argv) < 2:
        print("DRY READ ONLY — pass a seat address to send %d wei."
              % AMOUNT_WEI)
        return 0
    dest = sys.argv[1]
    assert dest.startswith("0x") and len(dest) == 42, "bad address"
    need = AMOUNT_WEI + GAS * gas_price
    assert balance > need, "MAD balance cannot cover the funding"
    raw, tx_hash = evm.build_signed_tx(
        priv, 8453, nonce, gas_price, GAS,
        bytes.fromhex(dest[2:]), AMOUNT_WEI, b"")
    sent = rpc("eth_sendRawTransaction", [raw])
    print("SENT %d wei to %s" % (AMOUNT_WEI, dest))
    print("tx: %s" % sent)
    print("explorer: https://basescan.org/tx/%s" % sent)
    return 0


if __name__ == "__main__":
    sys.exit(main())

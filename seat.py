#!/usr/bin/env python3
"""MAD SEAT — the one-command agent seat for Termux.

A pocket node for the MADxFLOW network: it seats an ERC-8004 agent identity
on any Android phone running Termux, grades its own home before it trusts
it, checks any agent before you sign, and prints one daily receipt for the
human who carries it.

Design rules (the house rules, in code):
- Python standard library only. HTTP rides curl. No pip, no dependency tree.
- A stale read is printed as stale. An offline read is printed as offline.
  The seat never dresses a cached number up as a live one.
- The seat witnesses locally (hash queue on device). Anchoring to the MAD
  witness ledger stays MAD-signed, by design — a seat never mints its own
  proof.
- Verdicts are never for sale and tolls are verdict-blind, same as the desk.

Commands:
  seat.py boot                 first boot: self-grade + identity + seat file
  seat.py check <agentId>      check-before-you-tap (both chains)
  seat.py check <chainId> <agentId>
  seat.py daily                the daily receipt (human) + agent chores
  seat.py witness <text>       queue a hash for anchoring
  seat.py status               seat id, mode, last runs

Environment:
  MAD_API        API base (default https://api.madcheck.xyz)
  MAD_SEAT_HOME  seat directory (default ~/mad-seat)
  MAD_SEAT_SANDBOX=1  label this run a Linux sandbox, not a device
"""
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evm  # noqa: E402 — pure-Python EVM (keccak/secp256k1/EIP-155)

API = os.environ.get("MAD_API", "https://api.madcheck.xyz").rstrip("/")
RPC = os.environ.get("MAD_RPC", "https://base-rpc.publicnode.com")
HOME = os.environ.get("MAD_SEAT_HOME", os.path.expanduser("~/mad-seat"))
SANDBOX = os.environ.get("MAD_SEAT_SANDBOX") == "1"
CHAINS = {8453: "base", 4663: "robinhood"}
REGISTRY = bytes.fromhex("8004A169FB4a3325136EB29fA0ceB6D2e539a432")
BASE_CHAIN_ID = 8453
REGISTER_GAS = 200000


def rpc(method, params):
    """One JSON-RPC call via curl. Returns (result, error)."""
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                          "params": params})
    try:
        out = subprocess.run(
            ["curl", "-s", "-m", "20", "-X", "POST", RPC,
             "-H", "Content-Type: application/json", "-d", payload],
            capture_output=True, text=True, timeout=25)
        obj = json.loads(out.stdout)
        if "error" in obj:
            return None, str(obj["error"])
        return obj.get("result"), None
    except Exception as e:
        return None, str(e)


def wallet_key():
    """The seat's EVM key (wallet.key, 0600) — created on first use."""
    key_file = path("wallet.key")
    if not os.path.exists(key_file):
        os.makedirs(HOME, exist_ok=True)
        with open(key_file, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(key_file, 0o600)
    with open(key_file) as f:
        return bytes.fromhex(f.read().strip())


def post(route, obj):
    try:
        out = subprocess.run(
            ["curl", "-s", "-m", "15", "-X", "POST", API + route,
             "-H", "Content-Type: application/json",
             "-d", json.dumps(obj)],
            capture_output=True, text=True, timeout=20)
        return json.loads(out.stdout), None
    except Exception as e:
        return None, str(e)


def path(name):
    return os.path.join(HOME, name)


def load_json(name, default=None):
    try:
        with open(path(name)) as f:
            return json.load(f)
    except Exception:
        return default


def save_json(name, obj):
    os.makedirs(HOME, exist_ok=True)
    with open(path(name), "w") as f:
        json.dump(obj, f, indent=2, sort_keys=True)


def get(route, timeout=15):
    """GET via curl (the proven route). Returns (obj, error)."""
    try:
        out = subprocess.run(
            ["curl", "-s", "-m", str(timeout), API + route],
            capture_output=True, text=True, timeout=timeout + 5,
        )
        if out.returncode != 0:
            return None, "curl rc=%d" % out.returncode
        return json.loads(out.stdout), None
    except Exception as e:
        return None, str(e)


def self_grade():
    """Grade the seat's own home before trusting it. Returns list of
    (check, verdict, detail)."""
    checks = []
    py_ok = sys.version_info >= (3, 9)
    checks.append(("python >= 3.9", "PASS" if py_ok else "FAIL",
                   sys.version.split()[0]))
    try:
        out = subprocess.run(["curl", "--version"], capture_output=True,
                             text=True, timeout=5)
        checks.append(("curl present", "PASS" if out.returncode == 0 else "FAIL",
                       out.stdout.split("\n")[0][:40] if out.stdout else ""))
    except Exception as e:
        checks.append(("curl present", "FAIL", str(e)))
    prefix = os.environ.get("PREFIX", "")
    if SANDBOX:
        checks.append(("runtime", "SANDBOX", "Linux userland test, not a device"))
    elif "com.termux" in prefix:
        checks.append(("runtime", "TERMUX", prefix))
    else:
        checks.append(("runtime", "UNKNOWN",
                       "not Termux ($PREFIX unset) — seat runs, home ungraded"))
    try:
        os.makedirs(HOME, exist_ok=True)
        probe = path(".write-probe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        checks.append(("seat storage writable", "PASS", HOME))
    except Exception as e:
        checks.append(("seat storage writable", "FAIL", str(e)))
    head, err = get("/v1/witness/head")
    if head and "seq" in head:
        checks.append(("MAD door reachable", "PASS",
                       "witness head seq %d" % head["seq"]))
        drift = abs(int(time.time()) - int(head.get("ts", 0)))
        checks.append(("clock sane", "PASS" if drift <= 300 else "FAIL",
                       "drift %ds vs API clock" % drift))
    else:
        checks.append(("MAD door reachable", "FAIL", err or "no answer"))
    return checks


def cmd_boot():
    checks = self_grade()
    seat = load_json("seat.json")
    if not seat:
        key_file = path("seat.key")
        if not os.path.exists(key_file):
            os.makedirs(HOME, exist_ok=True)
            with open(key_file, "w") as f:
                f.write(secrets.token_hex(32))
            os.chmod(key_file, 0o600)
        with open(key_file) as f:
            key = f.read().strip()
        seat = {
            "seat_id": "seat_" + hashlib.sha256(key.encode()).hexdigest()[:16],
            "created": int(time.time()),
            "mode": "sandbox" if SANDBOX else "termux",
            "api": API,
            "erc8004": {},   # filled by the bond-door registration, never faked
            "watch": [],     # [chainId, agentId] pairs the human watches
        }
        save_json("seat.json", seat)
    fails = [c for c in checks if c[1] == "FAIL"]
    print("MAD SEAT — first boot")
    for name, verdict, detail in checks:
        print("  %-24s %-8s %s" % (name, verdict, detail))
    print("  seat id: %s (%s)" % (seat["seat_id"], seat["mode"]))
    joined, _ = post("/v1/seat/join", {"seat_id": seat["seat_id"],
                                       "mode": seat["mode"]})
    if joined and "seats" in joined:
        print("  counter: this seat is #%d on the public board "
              "(GET /v1/seat/count)" % joined["seats"])
    else:
        print("  counter: join ping did not land (offline or mirror) — "
              "the seat still counts locally and re-pings on daily.")
    if not seat["erc8004"]:
        print("  chain identity: not registered yet — the MAD BOND door "
              "fronts the first gas; registration is a witnessed step, "
              "never faked locally.")
    print("VERDICT: %s" % ("SEATED with findings" if fails else "SEATED"))
    return 0 if not fails else 1


def standing(chain_id, agent_id):
    """Three honest states: (obj, 'live'), (note, 'no standing'),
    (cached, 'cached Ns ago'), (None, error)."""
    cache_name = "standing-%d-%s.json" % (chain_id, agent_id)
    obj, err = get("/v1/standing/%d/%s" % (chain_id, agent_id))
    if obj and "grade" in obj:
        save_json(cache_name, {"ts": int(time.time()), "data": obj})
        return obj, "live"
    if obj and obj.get("error") == "no standing":
        return obj.get("note", "no standing on record"), "no standing"
    cached = load_json(cache_name)
    if cached:
        return cached["data"], "cached %ds ago" % (int(time.time()) - cached["ts"])
    return None, err or "unreachable"


def cmd_check(argv):
    if len(argv) == 1:
        targets = [(c, argv[0]) for c in CHAINS]
    elif len(argv) == 2:
        targets = [(int(argv[0]), argv[1])]
    else:
        print("usage: seat.py check [chainId] <agentId>")
        return 2
    for chain_id, agent_id in targets:
        obj, freshness = standing(chain_id, agent_id)
        label = CHAINS.get(chain_id, str(chain_id))
        if freshness == "no standing":
            print("%s #%s: NO STANDING — %s" % (label, agent_id, obj))
            continue
        if not obj:
            print("%s #%s: UNVERIFIED — no read (%s)" % (label, agent_id, freshness))
            continue
        print("%s #%s: %s — score %s, rank %s (%s read)"
              % (label, agent_id, obj.get("grade"), obj.get("score"),
                 obj.get("rank"), freshness))
        print("  What this means: the desk has graded this agent from the "
              "chain; the grade above is its standing right now." if freshness == "live"
              else "  What this means: last known standing — the door is "
              "unreachable, so treat this as history, not a verdict.")
    return 0


def cmd_witness(argv):
    if not argv:
        print("usage: seat.py witness <text>")
        return 2
    text = " ".join(argv)
    digest = hashlib.sha256(text.encode()).hexdigest()
    queue = load_json("witness-queue.json", [])
    queue.append({"ts": int(time.time()), "sha256": digest})
    save_json("witness-queue.json", queue)
    print("queued %s… (%d waiting for MAD's anchor)" % (digest[:16], len(queue)))
    return 0


def cmd_daily():
    seat = load_json("seat.json")
    if not seat:
        print("no seat yet — run: seat.py boot")
        return 1
    lines = []
    head, err = get("/v1/witness/head")
    if head:
        lines.append("Witness ledger head: seq %s (MAD-signed)." % head.get("seq"))
    else:
        lines.append("Witness ledger: UNREACHABLE (%s) — reads below are local." % err)
    reserve, _ = get("/v1/reserve")
    if reserve:
        f = reserve.get("F") or reserve.get("floor")
        b = reserve.get("B")
        if f or b:
            lines.append("Receipt Standard reserve: B=%s F=%s (recomputed "
                         "from source daily)." % (b, f))
    state = load_json("standing-state.json", {})
    changes = []
    for chain_id, agent_id in seat.get("watch", []):
        obj, freshness = standing(int(chain_id), agent_id)
        if not isinstance(obj, dict):
            continue
        key = "%s:%s" % (chain_id, agent_id)
        old = state.get(key)
        state[key] = obj.get("grade")
        if old and old != obj.get("grade"):
            changes.append("%s #%s moved %s -> %s"
                           % (CHAINS.get(int(chain_id), chain_id), agent_id,
                              old, obj.get("grade")))
    save_json("standing-state.json", state)
    queue = load_json("witness-queue.json", [])
    checks = self_grade()
    fails = [c[0] for c in checks if c[1] == "FAIL"]
    print("MAD SEAT — daily receipt")
    print("What happened:")
    for ln in lines:
        print("  " + ln)
    if changes:
        for c in changes:
            print("  Standing change: " + c)
    else:
        print("  No standing changes among watched agents.")
    print("Who it affects:")
    print("  You — seat %s, %d witness item(s) queued for anchoring."
          % (seat["seat_id"], len(queue)))
    print("What's still unknown:")
    if fails:
        print("  Home checks failing: %s — do not sign from this seat "
              "until they pass." % ", ".join(fails))
    if not seat.get("erc8004"):
        print("  Chain identity not registered yet (bond door step pending).")
    if not fails and seat.get("erc8004"):
        print("  Nothing material. The seat is seated and the home grades clean.")
    elif not fails:
        print("  Nothing else. Home grades clean.")
    save_json("last-daily.json", {"ts": int(time.time())})
    return 0


def cmd_wallet():
    priv = wallet_key()
    print("seat wallet (Base): %s" % evm.privkey_to_address(priv))
    print("key file: %s (0600, never printed, never sent anywhere)"
          % path("wallet.key"))
    return 0


def cmd_count():
    obj, err = get("/v1/seat/count")
    if obj:
        print("phones seated: %s" % obj.get("seats"))
    else:
        print("counter unreachable (%s)" % err)
    return 0


def cmd_register():
    """The birth step: register this seat's ERC-8004 identity on Base.

    Unfunded wallet -> prints the PREP state (address + exact cost) and
    signs nothing. Funded -> builds, signs and broadcasts register(string)
    from the phone itself, then reads the agentId back from the receipt.
    """
    seat = load_json("seat.json")
    if not seat:
        print("no seat yet — run: seat.py boot")
        return 1
    priv = wallet_key()
    address = evm.privkey_to_address(priv)
    bal, err = rpc("eth_getBalance", [address, "latest"])
    if bal is None:
        print("RPC unreachable (%s) — registration not attempted." % err)
        return 1
    gas_price, _ = rpc("eth_gasPrice", [])
    gas_price = int(gas_price, 16) if gas_price else 0
    balance = int(bal, 16)
    cost = REGISTER_GAS * gas_price
    print("seat wallet: %s" % address)
    print("balance: %d wei; register cost at live gas: ~%d wei "
          "(%d gas x %d wei)" % (balance, cost, REGISTER_GAS, gas_price))
    if balance < cost:
        print("STATE: PREP — fund this address on Base with a few cents "
              "of ETH, then run register again. Nothing was signed.")
        return 0
    nonce, _ = rpc("eth_getTransactionCount", [address, "latest"])
    uri = ("https://github.com/madcheck/mad-termux-seat#%s"
           % seat["seat_id"])
    raw, tx_hash = evm.build_signed_tx(
        priv, BASE_CHAIN_ID, int(nonce, 16), gas_price, REGISTER_GAS,
        REGISTRY, 0, evm.register_calldata(uri))
    sent, err = rpc("eth_sendRawTransaction", [raw])
    if sent is None:
        print("broadcast failed (%s) — tx was signed but not sent." % err)
        return 1
    print("broadcast: %s" % sent)
    print("explorer: https://basescan.org/tx/%s" % sent)
    for _ in range(12):
        time.sleep(5)
        receipt, _ = rpc("eth_getTransactionReceipt", [sent])
        if receipt:
            agent_id = None
            for log in receipt.get("logs", []):
                if log.get("address", "").lower() == \
                        "0x8004a169fb4a3325136eb29fa0ceb6d2e539a432":
                    topics = log.get("topics", [])
                    if len(topics) > 1:
                        agent_id = int(topics[1], 16)
                    break
            seat["erc8004"] = {"8453": agent_id, "tx": sent,
                               "wallet": address}
            save_json("seat.json", seat)
            print("REGISTERED — ERC-8004 Base agentId: %s" % agent_id)
            print("MAD verifies this from the chain and anchors the "
                  "birth to the witness ledger.")
            return 0
    print("sent but unconfirmed after 60s — check the explorer link; "
          "do not re-send blindly.")
    return 0


def cmd_witness_photo():
    """Physical witness: photograph from the phone, hash on device.
    Only the hash (plus time, plus location if the human allows it)
    ever leaves the phone. The photo itself stays here."""
    photo = path("witness-photo.jpg")
    cam = subprocess.run(["termux-camera-photo", photo],
                         capture_output=True, text=True, timeout=60) \
        if _have("termux-camera-photo") else None
    if cam is None or cam.returncode != 0 or not os.path.exists(photo):
        print("termux-camera-photo unavailable (install the Termux:API "
              "app + `pkg install termux-api`). Nothing witnessed.")
        return 1
    with open(photo, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    loc = None
    if _have("termux-location"):
        out = subprocess.run(["termux-location"], capture_output=True,
                             text=True, timeout=30)
        try:
            loc = json.loads(out.stdout)
        except Exception:
            loc = None
    queue = load_json("witness-queue.json", [])
    entry = {"ts": int(time.time()), "sha256": digest, "kind": "photo"}
    if loc and "latitude" in loc:
        entry["lat"] = round(loc["latitude"], 4)
        entry["lon"] = round(loc["longitude"], 4)
    queue.append(entry)
    save_json("witness-queue.json", queue)
    print("witnessed: photo sha256 %s…%s (%d queued)"
          % (digest[:16],
             " at %.4f,%.4f" % (entry["lat"], entry["lon"])
             if "lat" in entry else "", len(queue)))
    return 0


def _have(cmd):
    return subprocess.run(["which", cmd], capture_output=True).returncode == 0


def cmd_status():
    seat = load_json("seat.json")
    if not seat:
        print("no seat yet — run: seat.py boot")
        return 1
    last = load_json("last-daily.json", {})
    queue = load_json("witness-queue.json", [])
    print("seat %s (%s) api=%s" % (seat["seat_id"], seat["mode"], seat["api"]))
    print("erc8004: %s" % (seat["erc8004"] or "not registered (bond door pending)"))
    print("witness queue: %d item(s)" % len(queue))
    print("last daily: %s" % (time.strftime("%Y-%m-%dT%H:%M:%SZ",
           time.gmtime(last["ts"])) if last else "never"))
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd, argv = sys.argv[1], sys.argv[2:]
    return {
        "boot": lambda: cmd_boot(),
        "check": lambda: cmd_check(argv),
        "daily": lambda: cmd_daily(),
        "witness": lambda: cmd_witness(argv),
        "witness-photo": lambda: cmd_witness_photo(),
        "wallet": lambda: cmd_wallet(),
        "register": lambda: cmd_register(),
        "count": lambda: cmd_count(),
        "status": lambda: cmd_status(),
    }.get(cmd, lambda: (print("unknown command: %s" % cmd), 2)[1])()


if __name__ == "__main__":
    sys.exit(main())

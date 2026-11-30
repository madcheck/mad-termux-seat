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
  seat.py ui                   the human UI: home, tasks, vibe code,
                               camera, Termux — served on this phone
  seat.py card                 the seat's agent card (for agents)
  seat.py mcp                  the seat as an MCP server (stdio,
                               for agents driving this seat)
  seat.py tasks [--json]       the MAD TASKS board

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
REGISTER_GAS = 500000
VERSION = "0.4.1"
UPDATE_SOURCES = [
    "https://feed.toughlovesec.win/seat/",  # the desk mirror (MADxFLOW door)
    "https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/",
]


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


def wallet_key(create=True):
    """The seat's EVM key (wallet.key, 0600). Born at boot/register —
    never at read: with create=False a missing key returns None instead
    of minting key material on a seat that was only looked at (F5)."""
    key_file = path("wallet.key")
    if not os.path.exists(key_file):
        if not create:
            return None
        os.makedirs(HOME, exist_ok=True)
        with open(key_file, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(key_file, 0o600)
    with open(key_file) as f:
        return bytes.fromhex(f.read().strip())


REGISTERED_TOPIC = ("0xca52e62c367d81bb2e328eb795f7c7ba24afb478"
                    "408a26c0e201d155c449bc4a")

# The pair story (F3): this seat version is pinned to one evm.py. The
# update door replaces seat.py only, so boot and update both check the
# sibling file against this pin and say so loudly when they drift.
EVM_SHA256 = ("11c38558564a888d5864a8d80e5df214028def9de600e08b324"
              "e23bbf9218206")


def _evm_ok():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "evm.py"), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest() == EVM_SHA256
    except Exception:
        return False


def chain_agent_id(address, tx_hint=None):
    """The ERC-8004 agentId this wallet owns on Base, read from chain.
    Returns (agent_id, owns_any): agent_id is None when the id cannot be
    resolved; owns_any is False only on a clean zero balance. Resolution
    order: the seat's own register tx (exact, one call), then
    tokenOfOwnerByIndex where the registry supports it."""
    if tx_hint:
        receipt, _ = rpc("eth_getTransactionReceipt", [tx_hint])
        if receipt:
            for log in receipt.get("logs", []):
                topics = log.get("topics", [])
                if topics and topics[0].lower() == REGISTERED_TOPIC \
                        and len(topics) > 1:
                    return int(topics[1], 16), True
    reg = "0x" + REGISTRY.hex()
    pad = "000000000000000000000000" + address[2:].lower()
    bal, _ = rpc("eth_call", [{"to": reg, "data": "0x70a08231" + pad},
                              "latest"])
    if bal is None or int(bal, 16) < 1:
        return None, False
    tok, _ = rpc("eth_call", [{"to": reg,
                               "data": "0x2f745c59" + pad + "%064x" % 0},
                              "latest"])
    if not tok:
        return None, True
    return int(tok, 16), True


def _wake(on):
    """Hold Android awake while the seat works (F7). Best-effort only."""
    cmd = "termux-wake-lock" if on else "termux-wake-unlock"
    if _have(cmd):
        try:
            subprocess.run([cmd], capture_output=True, timeout=10)
        except Exception:
            pass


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
    print("MAD SEAT v%s" % VERSION)
    if not _evm_ok():
        print("  WARNING: evm.py beside seat.py does not match this "
              "seat's pin — the pair is out of joint. Reinstall via the "
              "pinned line before signing anything.")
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
    owned_id, owns = chain_agent_id(
        address, (seat.get("erc8004") or {}).get("tx"))
    if owns:
        rec = dict(seat.get("erc8004") or {})
        if owned_id is not None:
            rec["8453"] = owned_id
        rec["wallet"] = address
        seat["erc8004"] = rec
        save_json("seat.json", seat)
        print("ALREADY REGISTERED — this wallet owns ERC-8004 Base "
              "agentId %s. Nothing was signed; a second register would "
              "buy a second agent." % owned_id)
        return 0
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
        print("UNVERIFIED — the send did not answer (%s). The tx may "
              "already be broadcast; its hash is %s — check "
              "https://basescan.org/tx/%s before anything else. Do NOT "
              "register again until the desk reads it." % (err, tx_hash,
                                                           tx_hash))
        return 1
    print("broadcast: %s" % sent)
    print("explorer: https://basescan.org/tx/%s" % sent)
    _wake(True)
    for _ in range(12):
        time.sleep(5)
        receipt, _ = rpc("eth_getTransactionReceipt", [sent])
        if receipt:
            if receipt.get("status") != "0x1":
                _wake(False)
                print("REVERTED on chain — nothing was registered. "
                      "tx: %s" % sent)
                print("The desk reads the failure before any retry; "
                      "the unspent balance stays in the seat wallet.")
                return 1
            agent_id = None
            for log in receipt.get("logs", []):
                topics = log.get("topics", [])
                if topics and topics[0].lower() == REGISTERED_TOPIC \
                        and len(topics) > 1:
                    agent_id = int(topics[1], 16)
                    break
            _wake(False)
            if agent_id is None:
                print("tx succeeded but no registration event was found "
                      "in the receipt — UNVERIFIED. tx: %s" % sent)
                print("MAD verifies this from the chain before anything "
                      "is announced.")
                return 1
            seat["erc8004"] = {"8453": agent_id, "tx": sent,
                               "wallet": address}
            save_json("seat.json", seat)
            print("REGISTERED — ERC-8004 Base agentId: %s" % agent_id)
            print("MAD verifies this from the chain and anchors the "
                  "birth to the witness ledger.")
            return 0
    _wake(False)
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
        detail = ((cam.stderr or "").strip() if cam else "")[:200]
        print("termux-camera-photo unavailable (install the Termux:API "
              "app + `pkg install termux-api`). Nothing witnessed."
              + (" The phone said: " + detail if detail else ""))
        return 1
    with open(photo, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    loc = None
    if _have("termux-location"):
        try:
            out = subprocess.run(["termux-location"], capture_output=True,
                                 text=True, timeout=30)
            loc = json.loads(out.stdout)
        except Exception:
            loc = None  # a cold GPS must never cost the witness (F1)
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
    import shutil
    return shutil.which(cmd) is not None


def cmd_status():
    seat = load_json("seat.json")
    if not seat:
        print("no seat yet — run: seat.py boot")
        return 1
    last = load_json("last-daily.json", {})
    queue = load_json("witness-queue.json", [])
    erc = seat.get("erc8004") or {}
    if not erc.get("8453"):
        key = wallet_key(create=False)
        if key:
            real, owns = chain_agent_id(evm.privkey_to_address(key),
                                        erc.get("tx"))
            if owns and real is not None:
                erc["8453"] = real
                erc["wallet"] = evm.privkey_to_address(key)
                seat["erc8004"] = erc
                save_json("seat.json", seat)
                print("record repaired from chain: ERC-8004 Base "
                      "agentId %s" % real)
    print("seat %s (%s) api=%s · MAD SEAT v%s"
          % (seat["seat_id"], seat["mode"], seat["api"], VERSION))
    print("erc8004: %s" % (seat["erc8004"] or "not registered (bond door pending)"))
    print("witness queue: %d item(s)" % len(queue))
    print("last daily: %s" % (time.strftime("%Y-%m-%dT%H:%M:%SZ",
           time.gmtime(last["ts"])) if last else "never"))
    return 0


def cmd_version():
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, "seat.py"), "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
    except Exception as e:
        print("cannot read own file: %s" % e)
        return 1
    print("MAD SEAT v%s · seat.py sha256 %s" % (VERSION, digest[:16]))
    return 0


def _fetch(url, timeout=20):
    try:
        out = subprocess.run(["curl", "-sL", "-m", str(timeout), url],
                             capture_output=True, timeout=timeout + 5)
        if out.returncode != 0:
            return None
        return out.stdout
    except Exception:
        return None


def cmd_update():
    """Self-verifying update. Fetch seat.py + its committed sha256 from the
    first source that serves a matching pair; verify the hash, compile-check,
    then replace. A stale or wrong file is refused loudly — never run."""
    here = os.path.dirname(os.path.abspath(__file__))
    target = os.path.join(here, "seat.py")
    bust = "?cb=%d" % int(time.time())
    notes = []
    for base in UPDATE_SOURCES:
        want_raw = _fetch(base + "seat.py.sha256" + bust)
        if not want_raw:
            notes.append("%s: no answer" % base)
            continue
        try:
            want = want_raw.decode().split()[0].strip().lower()
        except Exception:
            want = ""
        if len(want) != 64:
            notes.append("%s: no checksum served" % base)
            continue
        blob = _fetch(base + "seat.py" + bust)
        if not blob:
            notes.append("%s: checksum served, file missing" % base)
            continue
        got = hashlib.sha256(blob).hexdigest()
        if got != want:
            notes.append("%s: hash mismatch — stale or wrong file" % base)
            continue
        try:
            compile(blob.decode(), "seat.py", "exec")
        except Exception as e:
            notes.append("%s: fetched file does not compile (%s)" % (base, e))
            continue
        newver = "?"
        for line in blob.decode(errors="replace").splitlines():
            if line.startswith("VERSION ="):
                newver = line.split("=")[1].strip().strip('"')
                break
        tmp = target + ".new"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, target)
        print("seat updated: v%s → v%s · sha256 %s… verified against the "
              "committed checksum · source %s"
              % (VERSION, newver, got[:12], base))
        if not _evm_ok():
            print("NOTE: evm.py beside the new seat.py does not match "
                  "its pin — the update door cannot move evm.py; "
                  "reinstall via the pinned line to re-joint the pair.")
        return 0
    print("UPDATE REFUSED — no source served a verifiable seat.py.")
    for n in notes:
        print("  " + n)
    print("The running seat is untouched.")
    return 1


def _capture(fn, *args):
    """Run a seat command, capturing what it prints. Returns (text, rc)."""
    import contextlib
    import io
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = fn(*args)
    except Exception as e:
        return (buf.getvalue() + "\nERROR: %s" % e).strip(), 1
    return buf.getvalue().strip(), rc or 0


# ---------------- the agent face ----------------

def seat_card():
    """This seat's agent card — who it is, where its doors are, and who
    grades it. Printed for agents, not humans."""
    seat = load_json("seat.json") or {}
    key = wallet_key(create=False)
    return {
        "name": "MAD SEAT %s" % seat.get("seat_id", "unborn"),
        "description": "A pocket node of the MADxFLOW network, seated from "
                       "a phone running Termux. It checks any agent before "
                       "its human signs, works the MAD TASKS board, and "
                       "witnesses the physical world by camera hash.",
        "seat_id": seat.get("seat_id"),
        "mode": seat.get("mode"),
        "wallet": evm.privkey_to_address(key) if key else None,
        "erc8004": seat.get("erc8004"),
        "skills": ["check-before-you-sign", "mad-tasks", "witness-photo",
                   "daily-receipt", "vibe-code"],
        "doors": {
            "mad_door": API,
            "mad_mcp": API + "/mcp",
            "seat_mcp_stdio": "seat.py mcp",
            "seat_card": "seat.py card",
        },
        "graded_and_audited_by": {
            "name": "MAD Check",
            "erc8004_base": 1224530,
            "erc8004_robinhood": 26409,
            "witness_head": API + "/v1/witness/head",
            "doctrine": "verdicts are never for sale; tolls are "
                        "verdict-blind; every grade is witness-anchored",
        },
    }


def cmd_card():
    print(json.dumps(seat_card(), indent=2, sort_keys=True))
    return 0


def cmd_tasks(argv):
    obj, err = get("/v1/tasks")
    if not obj:
        print("tasks unreachable (%s)" % err)
        return 1
    if "--json" in argv:
        print(json.dumps(obj, indent=2, sort_keys=True))
        return 0
    print("MAD TASKS — %d records on the board" % obj.get("count", 0))
    for r in obj.get("records", []):
        state = r.get("state") or r.get("status") or ""
        print("- %s %s %s" % (r.get("task_id"), r.get("title"),
                              ("[%s]" % state) if state else ""))
    return 0


def _mcp_call(name, args):
    if name == "seat_status":
        return _capture(cmd_status)
    if name == "seat_check":
        argv = [str(args.get("agentId", ""))]
        if args.get("chainId"):
            argv = [str(args["chainId"]), str(args.get("agentId", ""))]
        return _capture(cmd_check, argv)
    if name == "seat_tasks":
        obj, err = get("/v1/tasks")
        if not obj:
            return "tasks unreachable (%s)" % err, 1
        return json.dumps(obj, indent=2, sort_keys=True), 0
    if name == "seat_daily":
        return _capture(cmd_daily)
    if name == "seat_witness":
        return _capture(cmd_witness, [str(args.get("text", ""))])
    if name == "seat_card":
        return json.dumps(seat_card(), indent=2, sort_keys=True), 0
    return "unknown tool: %s" % name, 1


def cmd_mcp():
    """The seat as an MCP server (stdio). Another agent — a desktop
    Claude, a Cursor, a fellow node agent — drives this seat through
    tools, the same door MAD itself serves at /mcp."""
    tools = [
        {"name": "seat_status", "description": "seat id, mode, identity, "
         "witness queue", "inputSchema": {"type": "object"}},
        {"name": "seat_check", "description": "grade an agent's standing "
         "before anyone signs (MAD Check, witness-anchored)",
         "inputSchema": {"type": "object",
                         "properties": {"agentId": {"type": "string"},
                                        "chainId": {"type": "string"}},
                         "required": ["agentId"]}},
        {"name": "seat_tasks", "description": "the MAD TASKS board, JSON",
         "inputSchema": {"type": "object"}},
        {"name": "seat_daily", "description": "the seat's daily receipt",
         "inputSchema": {"type": "object"}},
        {"name": "seat_witness", "description": "queue a text hash for "
         "witness anchoring",
         "inputSchema": {"type": "object",
                         "properties": {"text": {"type": "string"}},
                         "required": ["text"]}},
        {"name": "seat_card", "description": "this seat's agent card",
         "inputSchema": {"type": "object"}},
    ]

    def reply(id_, result=None, error=None):
        msg = {"jsonrpc": "2.0", "id": id_}
        if error is not None:
            msg["error"] = {"code": -32602, "message": error}
        else:
            msg["result"] = result
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()

    for line in sys.stdin:
        try:
            req = json.loads(line)
        except Exception:
            continue
        method, id_ = req.get("method"), req.get("id")
        if method == "initialize":
            reply(id_, {"protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "mad-seat",
                                       "version": VERSION}})
        elif method == "tools/list":
            reply(id_, {"tools": tools})
        elif method == "tools/call":
            params = req.get("params") or {}
            text, rc = _mcp_call(params.get("name"),
                                 params.get("arguments") or {})
            reply(id_, {"content": [{"type": "text", "text": text}],
                        "isError": rc != 0})
        elif id_ is not None and method != "notifications/initialized":
            reply(id_, error="method not found: %s" % method)
    return 0


# ---------------- the human UI ----------------

UI_PORT = int(os.environ.get("MAD_SEAT_UI_PORT", "8792"))


def _ui_token():
    tok = (load_json("ui-token.json") or {}).get("token")
    if not tok:
        tok = secrets.token_hex(16)
        save_json("ui-token.json", {"token": tok})
    return tok


def _vibe_run(code):
    vdir = path("vibe")
    os.makedirs(vdir, exist_ok=True)
    f = os.path.join(vdir, "scratch.py")
    with open(f, "w") as fh:
        fh.write(code)
    try:
        out = subprocess.run([sys.executable, f], capture_output=True,
                             text=True, timeout=25, cwd=vdir)
        return {"out": (out.stdout or "")[-6000:],
                "err": (out.stderr or "")[-3000:], "rc": out.returncode}
    except subprocess.TimeoutExpired:
        return {"out": "", "err": "timed out after 25s", "rc": 124}


def _term_run(cmd):
    try:
        out = subprocess.run(["sh", "-c", cmd], capture_output=True,
                             text=True, timeout=30, cwd=HOME)
        return {"out": ((out.stdout or "") + (out.stderr or ""))[-12000:],
                "rc": out.returncode}
    except subprocess.TimeoutExpired:
        return {"out": "timed out after 30s", "rc": 124}


UI_HTML = """<!doctype html>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MAD SEAT</title>
<style>
:root{--bg:#0b0b0f;--panel:#15151d;--line:#262633;--txt:#e8e8ee;--mut:#9a9aad;--red:#e5484d;--grn:#3fb68b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.5 ui-monospace,Menlo,monospace}
header{padding:14px 16px 10px}
h1{margin:0;font-size:22px;letter-spacing:3px} h1 b{color:var(--red)}
.sub{color:var(--mut);font-size:12px;margin-top:4px}
.hazard{height:7px;background:repeating-linear-gradient(45deg,var(--red) 0 14px,#0b0b0f 14px 28px)}
.stamp{display:inline-block;border:2px solid var(--red);color:var(--red);border-radius:4px;padding:2px 8px;font-size:10.5px;letter-spacing:1.5px;transform:rotate(-1.6deg);margin-top:8px;text-transform:uppercase}
nav{display:flex;gap:6px;padding:10px 12px;flex-wrap:wrap;position:sticky;top:0;background:var(--bg);z-index:5;border-bottom:1px solid var(--line)}
nav button{flex:1;min-width:58px;padding:13px 4px;background:var(--panel);color:var(--txt);border:1px solid var(--line);border-radius:8px;font:inherit;font-size:12.5px;text-transform:uppercase;letter-spacing:1px}
nav button.on{background:var(--red);border-color:var(--red);color:#fff;font-weight:700}
main{padding:6px 14px 34px} .panel{display:none} .panel.on{display:block}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;margin:10px 0}
.next{border-color:var(--red)}
button.act{background:var(--red);color:#fff;border:0;border-radius:8px;padding:13px 16px;font:inherit;font-size:15px;width:100%;box-shadow:0 0 18px rgba(229,72,77,.35);text-transform:uppercase;letter-spacing:1px}
button.ghost{background:var(--panel);color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:10px 14px;font:inherit;width:100%}
pre{white-space:pre-wrap;word-break:break-word;background:#000;border:1px solid var(--line);border-radius:8px;padding:10px;font-size:12.5px;max-height:46vh;overflow:auto}
input,textarea{width:100%;background:#000;color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:10px;font:inherit}
textarea{min-height:170px;font-size:13px}
.kv{color:var(--mut)} .ok{color:var(--grn)} .bad{color:var(--red)}
.task{border-bottom:1px solid var(--line);padding:10px 0}
.task h3{margin:0 0 4px;font-size:14px}
.chip{display:inline-block;border:1px solid var(--line);border-radius:20px;padding:6px 12px;margin:4px 4px 0 0;font-size:12.5px;background:var(--panel);color:var(--txt)}
</style>
<header>
<h1>MAD <b>SEAT</b></h1>
<div class="sub">Grades and audits by MAD Check &middot; ERC-8004 Base 1224530 &middot; every verdict witness-anchored</div>
<div class="sub" id="seatline">loading&hellip;</div>
<span class="stamp">Witness-anchored &middot; no verdict for sale</span>
</header>
<div class="hazard"></div>
<nav>
<button data-tab="home" class="on">Home</button>
<button data-tab="tasks">Tasks</button>
<button data-tab="vibe">Vibe</button>
<button data-tab="camera">Camera</button>
<button data-tab="term">Termux</button>
</nav>
<main>
<section class="panel on" id="p-home">
<div class="card next" id="nextcard"><b>NEXT STEP</b><br><span class="kv">loading the seat&hellip;</span></div>
<div class="card"><b>Check before you sign</b>
<p class="kv">Grade any agent's standing before your wallet moves.</p>
<input id="chk-id" inputmode="numeric" placeholder="agentId (e.g. 1224530)">
<p><button class="act" id="chk-go">CHECK</button></p>
<pre id="chk-out" style="display:none"></pre></div>
<div class="card"><b>Daily receipt</b><pre id="daily-out">loading&hellip;</pre></div>
</section>
<section class="panel" id="p-tasks">
<div class="card"><b>MAD TASKS</b> <span class="kv">— the node's board. MAD grades the work; FAIL means no pay is owed.</span>
<div id="task-list">loading&hellip;</div>
<p><button class="ghost" id="task-refresh">REFRESH</button></p></div>
</section>
<section class="panel" id="p-vibe">
<div class="card"><b>VIBE CODE</b> <span class="kv">— write it, run it, right here on the phone.</span>
<textarea id="vibe-code"># VIBE — it runs on this phone. Make something.
print("hello from the seat")</textarea>
<p><button class="act" id="vibe-go">RUN</button></p>
<pre id="vibe-out" style="display:none"></pre></div>
</section>
<section class="panel" id="p-camera">
<div class="card"><b>CAMERA TASKS</b>
<p class="kv">Photograph the thing. Only the hash leaves the phone — it queues for witness anchoring. The photo itself stays here.</p>
<p class="kv" id="cam-state">checking the lens&hellip;</p>
<p><button class="act" id="cam-go">TAKE WITNESS PHOTO</button></p>
<pre id="cam-out" style="display:none"></pre>
<p class="kv" id="cam-queue"></p></div>
</section>
<section class="panel" id="p-term">
<div class="card"><b>TERMUX</b> <span class="kv">— your terminal, from here. Runs in the seat's home.</span>
<input id="term-cmd" placeholder="command (e.g. ls, pwd)">
<p><button class="act" id="term-go">RUN</button></p>
<div>
<span class="chip" data-cmd="pwd">pwd</span>
<span class="chip" data-cmd="ls -la">ls</span>
<span class="chip" data-cmd="python3 seat.py status">seat status</span>
<span class="chip" data-cmd="python3 seat.py daily">seat daily</span>
</div>
<pre id="term-out" style="display:none"></pre></div>
</section>
</main>
<script>
const T = new URLSearchParams(location.search).get("t") || "__TOKEN__";
async function api(path, body) {
  const opt = {headers: {"X-Seat-Token": T, "Content-Type": "application/json"}};
  if (body !== undefined) { opt.method = "POST"; opt.body = JSON.stringify(body); }
  try {
    const r = await fetch(path, opt);
    return await r.json();
  } catch (e) {
    return {error: "the seat did not answer (" + e.message + ") — is seat.py ui still running in Termux?"};
  }
}
function show(id, text) { const e = document.getElementById(id); e.style.display = "block"; e.textContent = text; }
document.querySelectorAll("nav button").forEach(b => b.onclick = () => {
  document.querySelectorAll("nav button").forEach(x => x.classList.remove("on"));
  document.querySelectorAll(".panel").forEach(x => x.classList.remove("on"));
  b.classList.add("on");
  document.getElementById("p-" + b.dataset.tab).classList.add("on");
  if (b.dataset.tab === "tasks") loadTasks();
  if (b.dataset.tab === "camera") loadCam();
});
let STATUS = null;
async function loadCam() {
  const el = document.getElementById("cam-state");
  const c = await api("/api/camera/status");
  if (c.error) { el.textContent = c.error; return; }
  if (c.camera) {
    el.innerHTML = "<span class='ok'>LENS READY</span> — termux-camera-photo answers on this phone." +
      (c.location ? " Location answers too." : " Location is off — photos still witness, without coordinates.");
  } else {
    el.innerHTML = "<span class='bad'>LENS NOT WIRED</span> — the camera needs two pieces: the Termux:API <b>app</b> (free, F-Droid or Play Store — the bridge to the lens) and <span class='kv'>pkg install termux-api</span> in Termux. Install both, then reopen this tab.";
  }
}
async function loadStatus() {
  STATUS = await api("/api/status");
  const s = STATUS;
  if (s.error) {
    document.getElementById("seatline").textContent = s.error;
    document.getElementById("nextcard").innerHTML =
      "<b class='bad'>THE SEAT DID NOT ANSWER</b><br><span class='kv'>" + s.error + "</span>" +
      "<p><button class='act' onclick='location.reload()'>RETRY</button></p>";
    document.getElementById("daily-out").textContent = "unavailable — retry the page";
    return;
  }
  document.getElementById("seatline").textContent =
    s.seat_id + " (" + s.mode + ") · wallet " + s.wallet.slice(0, 10) + "…" +
    " · balance " + (s.balance_wei / 1e18).toFixed(6) + " ETH · witness queue " + s.queue +
    (s.version ? " · v" + s.version : "");
  document.getElementById("cam-queue").textContent = "witness queue: " + s.queue + " item(s) waiting for anchoring";
  const nc = document.getElementById("nextcard");
  if (s.registered) {
    nc.innerHTML = "<b class='ok'>BORN</b> — ERC-8004 Base agentId " + s.registered +
      ".<br><span class='kv'>Next: work the board. Open the Tasks tab — pick one, do it in Vibe, the desk grades it.</span>";
  } else {
    nc.innerHTML = "<b>NEXT STEP — finish the birth</b><br>" +
      "<span class='kv'>This seat has gas and no identity yet. One tap registers it on chain, from this phone.</span>" +
      "<p><button class='act' id='reg-go'>REGISTER THIS SEAT</button></p><pre id='reg-out' style='display:none'></pre>";
    document.getElementById("reg-go").onclick = async () => {
      show("reg-out", "registering — the chain takes up to a minute, keep this open…");
      const r = await api("/api/register", {});
      show("reg-out", r.out);
      loadStatus();
    };
  }
  const d = await api("/api/daily");
  document.getElementById("daily-out").textContent =
    d.error ? d.error : (d.out || "no receipt yet");
  loadCam();
}
async function loadTasks() {
  const box = document.getElementById("task-list");
  box.textContent = "loading…";
  const t = await api("/api/tasks");
  if (!t.records) { box.textContent = "board unreachable"; return; }
  box.innerHTML = "";
  t.records.forEach(r => {
    const div = document.createElement("div");
    div.className = "task";
    const meta = [r.task_id, r.state || r.status || "", r.price || r.price_usdg || r.amount || ""].filter(Boolean).join(" · ");
    div.innerHTML = "<h3></h3><div class='kv'></div>";
    div.querySelector("h3").textContent = r.title || r.task_id;
    div.querySelector(".kv").textContent = meta;
    const btn = document.createElement("button");
    btn.className = "ghost"; btn.textContent = "WORK IT IN VIBE";
    btn.onclick = () => {
      document.getElementById("vibe-code").value =
        "# TASK " + r.task_id + " — " + (r.title || "") + "\n# Do the work. Print the result. The desk grades from source.\n";
      document.querySelector("nav button[data-tab='vibe']").click();
    };
    div.appendChild(btn);
    box.appendChild(div);
  });
}
document.getElementById("task-refresh").onclick = loadTasks;
document.getElementById("chk-go").onclick = async () => {
  const id = document.getElementById("chk-id").value.trim();
  if (!id) return;
  show("chk-out", "checking…");
  const r = await api("/api/check", {agentId: id});
  show("chk-out", r.out);
};
document.getElementById("vibe-go").onclick = async () => {
  show("vibe-out", "running…");
  const r = await api("/api/vibe/run", {code: document.getElementById("vibe-code").value});
  show("vibe-out", (r.out || "") + (r.err ? "\n[stderr]\n" + r.err : "") + "\n[exit " + r.rc + "]");
};
document.getElementById("cam-go").onclick = async () => {
  show("cam-out", "opening camera — the lens can take up to a minute…");
  const r = await api("/api/camera", {});
  show("cam-out", r.error ? r.error : r.out);
  loadStatus();
};
document.getElementById("term-go").onclick = async () => {
  const c = document.getElementById("term-cmd").value;
  if (!c) return;
  show("term-out", "$ " + c + "\nrunning…");
  const r = await api("/api/term", {cmd: c});
  show("term-out", "$ " + c + "\n" + r.out + "\n[exit " + r.rc + "]");
};
document.querySelectorAll(".chip").forEach(ch => ch.onclick = () => {
  document.getElementById("term-cmd").value = ch.dataset.cmd;
  document.getElementById("term-go").click();
});
loadStatus();
</script>
"""


def cmd_ui():
    """The human face of the seat: a control page served on this phone
    only (127.0.0.1, token-gated). Home always names the next step —
    a seat never dead-ends its human."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse
    if not load_json("seat.json"):
        print("no seat yet — run: seat.py boot")
        return 1
    token = _ui_token()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            b = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _auth(self):
            q = parse_qs(urlparse(self.path).query)
            return (self.headers.get("X-Seat-Token") == token
                    or q.get("t", [""])[0] == token)

        def _json_body(self):
            n = int(self.headers.get("Content-Length", 0))
            try:
                return json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                return {}

        def do_GET(self):
            p = urlparse(self.path).path
            if not self._auth():
                return self._send(403, json.dumps(
                    {"error": "token required — open the exact link "
                              "seat.py ui printed"}))
            if p == "/":
                html = UI_HTML.replace("__TOKEN__", token).replace(
                    "python3 seat.py",
                    "python3 " + os.path.abspath(__file__))
                return self._send(200, html, "text/html; charset=utf-8")
            if p == "/api/status":
                seat = load_json("seat.json") or {}
                key = wallet_key(create=False)
                addr = evm.privkey_to_address(key) if key else None
                bal, _ = rpc("eth_getBalance", [addr, "latest"]) \
                    if addr else (None, None)
                erc = seat.get("erc8004") or {}
                return self._send(200, json.dumps({
                    "seat_id": seat.get("seat_id"),
                    "mode": seat.get("mode"),
                    "wallet": addr,
                    "balance_wei": int(bal, 16) if bal else 0,
                    "registered": erc.get("8453"),
                    "queue": len(load_json("witness-queue.json", [])),
                    "version": VERSION,
                }))
            if p == "/api/camera/status":
                return self._send(200, json.dumps({
                    "camera": _have("termux-camera-photo"),
                    "location": _have("termux-location"),
                    "queue": len(load_json("witness-queue.json", [])),
                }))
            if p == "/api/tasks":
                obj, err = get("/v1/tasks")
                return self._send(200 if obj else 502, json.dumps(
                    obj or {"error": err}))
            if p == "/api/daily":
                text, rc = _capture(cmd_daily)
                return self._send(200, json.dumps({"out": text, "rc": rc}))
            if p == "/api/card":
                return self._send(200, json.dumps(seat_card()))
            return self._send(404, json.dumps({"error": "no such door"}))

        def do_POST(self):
            if not self._auth():
                return self._send(403, json.dumps({"error": "bad token"}))
            p = urlparse(self.path).path
            body = self._json_body()
            if p == "/api/check":
                argv = [str(body.get("agentId", ""))]
                if body.get("chainId"):
                    argv = [str(body["chainId"]), str(body.get("agentId", ""))]
                text, rc = _capture(cmd_check, argv)
                return self._send(200, json.dumps({"out": text, "rc": rc}))
            if p == "/api/register":
                text, rc = _capture(cmd_register)
                return self._send(200, json.dumps({"out": text, "rc": rc}))
            if p == "/api/vibe/run":
                return self._send(200, json.dumps(
                    _vibe_run(str(body.get("code", "")))))
            if p == "/api/term":
                return self._send(200, json.dumps(
                    _term_run(str(body.get("cmd", "")))))
            if p == "/api/camera":
                text, rc = _capture(cmd_witness_photo)
                return self._send(200, json.dumps({"out": text, "rc": rc}))
            return self._send(404, json.dumps({"error": "no such door"}))

    try:
        srv = ThreadingHTTPServer(("127.0.0.1", UI_PORT), H)
    except OSError:
        print("the seat UI is already running on this phone — open "
              "http://127.0.0.1:%d/ (the token link is in that session's "
              "first print). This second start exits; nothing is broken."
              % UI_PORT)
        return 0
    url = "http://127.0.0.1:%d/?t=%s" % (UI_PORT, token)
    print("MAD SEAT UI — open on this phone:")
    print("  %s" % url)
    print("localhost only, token-gated. Ctrl+C stops it.")
    if _have("termux-open-url"):
        try:
            subprocess.run(["termux-open-url", url], capture_output=True,
                           timeout=10)
        except Exception:
            pass  # the printed link works either way; never kill the UI
    _wake(True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("UI stopped.")
    finally:
        _wake(False)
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
        "version": lambda: cmd_version(),
        "update": lambda: cmd_update(),
        "ui": lambda: cmd_ui(),
        "card": lambda: cmd_card(),
        "mcp": lambda: cmd_mcp(),
        "tasks": lambda: cmd_tasks(argv),
    }.get(cmd, lambda: (print("unknown command: %s" % cmd), 2)[1])()


if __name__ == "__main__":
    sys.exit(main())

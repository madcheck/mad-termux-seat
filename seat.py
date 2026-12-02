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

MAD PHONE (v0.7.0): the seat is the agent's smartphone — the everyday apps
an agent needs, built the way an agent thinks: WALL CHECK before it uses a
site, CHECK before it pays an agent, SEAL discipline before it signs,
TASKS for work, WITNESS for proof, PULSE for proof of life, WATCH while
the human is away. No app dead-ends; every screen names the next step.

Commands:
  seat.py boot                 first boot: self-grade + identity + seat file
  seat.py register [chainId]   register this seat's ERC-8004 identity —
                               8453 Base (default), 4663 Robinhood
  seat.py wall <site>          will an agent hit a wall here? doors + walls
  seat.py check <agentId>      check-before-you-tap (both chains)
  seat.py check <chainId> <agentId>
  seat.py daily                the daily receipt (human) + agent chores
  seat.py witness <text>       queue a hash for anchoring
  seat.py status               seat id, mode, last runs
  seat.py ui                   the human UI: home, tasks, vibe code,
                               camera, Termux — served on this phone
  seat.py serve                the UI server with no browser and no
                               terminal attached — the receiving end
                               start-phone.sh (and the app) starts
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
RPC_ROBINHOOD = os.environ.get("MAD_RPC_ROBINHOOD",
                               "https://rpc.mainnet.chain.robinhood.com")
HOME = os.environ.get("MAD_SEAT_HOME", os.path.expanduser("~/mad-seat"))
SANDBOX = os.environ.get("MAD_SEAT_SANDBOX") == "1"
CHAINS = {8453: "base", 4663: "robinhood"}
CHAIN_RPCS = {8453: RPC, 4663: RPC_ROBINHOOD}
CHAIN_LABELS = {8453: "Base", 4663: "Robinhood"}
EXPLORERS = {8453: "https://basescan.org/tx/",
             4663: "https://robinhoodchain.blockscout.com/tx/"}
REGISTRY = bytes.fromhex("8004A169FB4a3325136EB29fA0ceB6D2e539a432")
BASE_CHAIN_ID = 8453
REGISTER_GAS = 500000
VERSION = "0.7.3"
UPDATE_SOURCES = [
    "https://feed.toughlovesec.win/seat/",  # the desk mirror (MADxFLOW door)
    "https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/",
]


def rpc(method, params, url=None):
    """One JSON-RPC call via curl. Returns (result, error). url picks
    the chain's endpoint; default is the Base RPC the seat was born
    with — every pre-0.7.3 caller behaves exactly as before."""
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                          "params": params})
    try:
        out = subprocess.run(
            ["curl", "-s", "-m", "20", "-X", "POST", url or RPC,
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


def chain_agent_id(address, tx_hint=None, url=None):
    """The ERC-8004 agentId this wallet owns on one chain, read from
    that chain (url picks the endpoint; default Base). Returns
    (agent_id, owns_any): agent_id is None when the id cannot be
    resolved; owns_any is False only on a clean zero balance. Resolution
    order: the seat's own register tx (exact, one call), then
    tokenOfOwnerByIndex where the registry supports it."""
    if tx_hint:
        receipt, _ = rpc("eth_getTransactionReceipt", [tx_hint], url)
        if receipt:
            for log in receipt.get("logs", []):
                topics = log.get("topics", [])
                if topics and topics[0].lower() == REGISTERED_TOPIC \
                        and len(topics) > 1:
                    return int(topics[1], 16), True
    reg = "0x" + REGISTRY.hex()
    pad = "000000000000000000000000" + address[2:].lower()
    bal, _ = rpc("eth_call", [{"to": reg, "data": "0x70a08231" + pad},
                              "latest"], url)
    if bal is None or int(bal, 16) < 1:
        return None, False
    tok, _ = rpc("eth_call", [{"to": reg,
                               "data": "0x2f745c59" + pad + "%064x" % 0},
                              "latest"], url)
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
    _write_start_phone()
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


def _curl(url, data=None):
    """One fetch, the seat's way: curl, body + status code, never a guess."""
    args = ["curl", "-s", "-L", "-m", "10", "-A", "MadSeat/" + VERSION,
            "-o", "-", "-w", "\n%{http_code}"]
    if data is not None:
        args += ["-X", "POST", "-H", "Content-Type: application/json",
                 "-H", "Accept: application/json, text/event-stream",
                 "-d", data]
    args.append(url)
    try:
        out = subprocess.run(args, capture_output=True, timeout=16).stdout
        body, _, code = out.rpartition(b"\n")
        return int(code), body
    except Exception:
        return 0, b""


WALL_SIGNALS = [
    ("captcha / human check", ["captcha", "verify you are human",
                               "are you a robot", "checking your browser",
                               "human verification", "just a moment"]),
    ("a human thumb (biometric)", ["face id", "fingerprint", "biometric",
                                    "passkey", "touch id"]),
    ("SMS only", ["text message", "sms code", "enter your phone",
                  "phone number to continue", "message and data rates"]),
    ("the app wall", ["download our app", "get the app", "open in the app"]),
]


def wall_report(target):
    """Will an agent hit a wall at this site? Doors first, walls second —
    the check MVA's phone asked for, as a tool. Returns (lines, verdict)."""
    t = target.strip()
    for p in ("https://", "http://"):
        if t.lower().startswith(p):
            t = t[len(p):]
    host = t.split("/")[0]
    base = "https://" + host
    lines = []
    code, body = _curl(base + "/")
    if code == 0:
        return (["%s: NO ANSWER — the site did not respond at all." % host],
                "NO ANSWER")
    text = body.decode("utf-8", "replace").lower()
    lines.append("site answers: HTTP %d (%s bytes)" % (code, f"{len(body):,}"))
    doors = 0
    for path, label in [("/llms.txt", "llms.txt"), ("/agent.json", "agent.json"),
                        ("/.well-known/agent.json", "well-known agent.json"),
                        ("/openapi.json", "openapi.json"),
                        ("/robots.txt", "robots.txt")]:
        c, b = _curl(base + path)
        real = c == 200 and len(b) > 0 and b != body
        doors += 1 if real else 0
        lines.append("  %s %s — HTTP %d" % ("OPEN " if real else "shut ",
                                            label, c))
    c, b = _curl(base + "/mcp", data='{"jsonrpc":"2.0","id":1,"method":'
                 '"initialize","params":{"protocolVersion":"2025-03-26",'
                 '"capabilities":{},"clientInfo":{"name":"mad-seat",'
                 '"version":"' + VERSION + '"}}}')
    mcp = c == 401 or b'"jsonrpc"' in b
    doors += 1 if mcp else 0
    lines.append("  %s MCP door — HTTP %d" % ("OPEN " if mcp else "shut ", c))
    walls = [name for name, marks in WALL_SIGNALS
             if any(m in text for m in marks)]
    blanket = code in (401, 403)
    if blanket and doors == 0:
        verdict = "WALLED"
        lines.append("verdict: WALLED — the front door itself refuses "
                     "(HTTP %d) and no agent door answers." % code)
    elif walls:
        verdict = "HUMAN DOOR"
        lines.append("verdict: HUMAN DOOR — the site answers, but the door "
                     "wants %s." % ", ".join(walls))
        lines.append("an agent can look; it cannot get in alone. The human "
                     "carries this one, or the work goes to a door with an API.")
    elif doors >= 3:
        verdict = "OPEN"
        lines.append("verdict: OPEN — %d agent doors answer. An agent can "
                     "work here." % doors)
    elif doors >= 1:
        verdict = "THIN DOOR"
        lines.append("verdict: THIN DOOR — %d agent door(s) answer; the rest "
                     "of the house is human-only." % doors)
    else:
        verdict = "NO DOOR"
        lines.append("verdict: NO DOOR — the site answers humans only. "
                     "Every agent door is shut.")
    return lines, verdict


def cmd_wall(argv):
    if len(argv) != 1:
        print("usage: seat.py wall <site>   (e.g. seat.py wall schiffy.gold)")
        return 2
    lines, verdict = wall_report(argv[0])
    for ln in lines:
        print(ln)
    print("next: %s" % ("use it — and check the counterparty before you pay."
                        if verdict == "OPEN" else
                        "check the counterparty instead: seat.py check "
                        "<agentId> — or bring the human this exact verdict."))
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


def cmd_register(argv):
    """Register this seat's ERC-8004 identity on one chain — Base
    (8453, the birth chain, default) or Robinhood (4663). The registry
    is the same address on both; the seat's own wallet signs, on the
    phone, per chain. Records merge into seat.json's erc8004 map, one
    key per chain — registering a second chain never erases the first.

    Unfunded wallet -> prints the PREP state (address + exact cost)
    and signs nothing. Funded -> builds, signs and broadcasts
    register(string) from the phone itself, then reads the agentId
    back from the receipt. Already owning an id on the target chain
    prints it and signs nothing.
    """
    chain_id = BASE_CHAIN_ID
    if argv:
        if len(argv) == 1 and argv[0].isdigit() \
                and int(argv[0]) in CHAINS:
            chain_id = int(argv[0])
        else:
            print("usage: seat.py register [chainId] — 8453 Base "
                  "(default), 4663 Robinhood")
            return 2
    url = CHAIN_RPCS[chain_id]
    label = CHAIN_LABELS[chain_id]
    explorer = EXPLORERS[chain_id]
    seat = load_json("seat.json")
    if not seat:
        print("no seat yet — run: seat.py boot")
        return 1
    priv = wallet_key()
    address = evm.privkey_to_address(priv)
    rec = dict(seat.get("erc8004") or {})
    tx_hint = rec.get("tx") if chain_id == BASE_CHAIN_ID \
        else rec.get("tx%d" % chain_id)
    owned_id, owns = chain_agent_id(address, tx_hint, url)
    if owns:
        if owned_id is not None:
            rec[str(chain_id)] = owned_id
        rec["wallet"] = address
        seat["erc8004"] = rec
        save_json("seat.json", seat)
        print("ALREADY REGISTERED — this wallet owns ERC-8004 %s "
              "agentId %s. Nothing was signed; a second register would "
              "buy a second agent." % (label, owned_id))
        return 0
    bal, err = rpc("eth_getBalance", [address, "latest"], url)
    if bal is None:
        print("RPC unreachable (%s) — registration not attempted." % err)
        return 1
    gas_price, _ = rpc("eth_gasPrice", [], url)
    gas_price = int(gas_price, 16) if gas_price else 0
    balance = int(bal, 16)
    cost = REGISTER_GAS * gas_price
    print("seat wallet: %s" % address)
    print("chain: %s (%d); balance: %d wei; register cost at live "
          "gas: ~%d wei (%d gas x %d wei)"
          % (label, chain_id, balance, cost, REGISTER_GAS, gas_price))
    if balance < cost:
        print("STATE: PREP — fund this address on %s with a few cents "
              "of ETH, then run register again. Nothing was signed."
              % label)
        return 0
    nonce, _ = rpc("eth_getTransactionCount", [address, "latest"], url)
    uri = ("https://github.com/madcheck/mad-termux-seat#%s"
           % seat["seat_id"])
    raw, tx_hash = evm.build_signed_tx(
        priv, chain_id, int(nonce, 16), gas_price, REGISTER_GAS,
        REGISTRY, 0, evm.register_calldata(uri))
    sent, err = rpc("eth_sendRawTransaction", [raw], url)
    if sent is None:
        print("UNVERIFIED — the send did not answer (%s). The tx may "
              "already be broadcast; its hash is %s — check "
              "%s%s before anything else. Do NOT register again "
              "until the desk reads it." % (err, tx_hash, explorer,
                                            tx_hash))
        return 1
    print("broadcast: %s" % sent)
    print("explorer: %s%s" % (explorer, sent))
    _wake(True)
    for _ in range(12):
        time.sleep(5)
        receipt, _ = rpc("eth_getTransactionReceipt", [sent], url)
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
            rec[str(chain_id)] = agent_id
            if chain_id == BASE_CHAIN_ID:
                rec["tx"] = sent
            else:
                rec["tx%d" % chain_id] = sent
            rec["wallet"] = address
            seat["erc8004"] = rec
            save_json("seat.json", seat)
            print("REGISTERED — ERC-8004 %s agentId: %s"
                  % (label, agent_id))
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


START_PHONE_SH = r"""#!/data/data/com.termux/files/usr/bin/sh
# MAD SEAT — start the phone without a terminal.
# Written by seat.py into the seat home; this text lives in seat.py,
# so it rides the seat.py pin — there is no third pin to drift.
# The 1-800-AGENT app fires this through Termux's RUN_COMMAND door:
# it starts the seat UI server if the port is not answering, waits
# for it, reads the seat token from the seat's own local state, and
# opens the phone UI in the browser. The user lands on the phone;
# no terminal ever shows. Idempotent: a second run starts nothing
# and just opens the link.
# Version-aware since v0.7.3: a server started by an OLD seat serves
# its old page from memory forever — the file on disk can be brand
# new while the browser still gets the old version's page. If what
# answers the port is not this seat.py's version, this script stops
# it and starts the current one instead of opening the stale page.
SEAT_HOME="${MAD_SEAT_HOME:-$HOME/mad-seat}"
PORT="${MAD_SEAT_UI_PORT:-8792}"
SEAT_PY="$SEAT_HOME/seat.py"
if [ ! -f "$SEAT_PY" ] && [ -n "$PREFIX" ] && [ -f "$PREFIX/share/mad-seat/seat.py" ]; then
  SEAT_PY="$PREFIX/share/mad-seat/seat.py"
fi
TOKEN_FILE="$SEAT_HOME/ui-token.json"
LOG="$SEAT_HOME/serve.log"
EXPECTED=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$SEAT_PY" | head -n 1)
TOKEN=""
if [ -f "$TOKEN_FILE" ]; then
  TOKEN=$(sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([a-f0-9]*\)".*/\1/p' "$TOKEN_FILE" | head -n 1)
fi

answering() { curl -s -m 3 -o /dev/null "http://127.0.0.1:$PORT/" 2>/dev/null; }

serving_version() {
  [ -n "$TOKEN" ] || return 0
  curl -s -m 3 -H "X-Seat-Token: $TOKEN" "http://127.0.0.1:$PORT/api/status" 2>/dev/null \
    | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1
}

if answering; then
  V="$(serving_version)"
  if [ -n "$EXPECTED" ] && [ -n "$V" ] && [ "$V" != "$EXPECTED" ]; then
    echo "MAD SEAT: a v$V server is still running — stopping it so v$EXPECTED can serve." >> "$LOG"
    pkill -f "seat.py serve" 2>/dev/null || true
    pkill -f "seat.py ui" 2>/dev/null || true
    i=0
    while answering && [ $i -lt 10 ]; do i=$((i + 1)); sleep 1; done
  fi
fi

if ! answering; then
  MAD_SEAT_HOME="$SEAT_HOME" nohup python3 "$SEAT_PY" serve >> "$LOG" 2>&1 &
fi

# wait for the server AND its token (the token is born with the server)
i=0
TOKEN=""
while [ $i -lt 30 ]; do
  if answering && [ -f "$TOKEN_FILE" ]; then
    TOKEN=$(sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([a-f0-9]*\)".*/\1/p' "$TOKEN_FILE" | head -n 1)
    [ -n "$TOKEN" ] && break
  fi
  i=$((i + 1))
  sleep 1
done

if [ -n "$TOKEN" ]; then
  termux-open-url "http://127.0.0.1:$PORT/?t=$TOKEN"
else
  echo "MAD SEAT: the phone did not answer in 30s — see $LOG" >&2
  exit 1
fi
"""


def _write_start_phone():
    """(Re)write start-phone.sh into the seat home — at boot and at
    every UI/serve start, so the no-terminal door self-heals if the
    file is deleted. An identical file is left untouched."""
    try:
        os.makedirs(HOME, exist_ok=True)
        p = path("start-phone.sh")
        cur = None
        if os.path.exists(p):
            with open(p) as f:
                cur = f.read()
        if cur != START_PHONE_SH:
            with open(p, "w") as f:
                f.write(START_PHONE_SH)
        os.chmod(p, 0o755)
    except Exception:
        pass  # the phone script is a door, never a boot blocker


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


UI_TABS = ("home", "tasks", "vibe", "camera", "term")


def _ui_status():
    """The /api/status payload, shared by the JSON door and the
    server-side page render — one source of truth for the seat line."""
    seat = load_json("seat.json") or {}
    key = wallet_key(create=False)
    addr = evm.privkey_to_address(key) if key else None
    bal, _ = rpc("eth_getBalance", [addr, "latest"]) if addr else (None, None)
    erc = seat.get("erc8004") or {}
    return {
        "seat_id": seat.get("seat_id"),
        "mode": seat.get("mode"),
        "wallet": addr,
        "balance_wei": int(bal, 16) if bal else 0,
        "registered": erc.get("8453"),
        "queue": len(load_json("witness-queue.json", [])),
        "version": VERSION,
    }


def _ui_tasks_html():
    """The MAD TASKS board, rendered into the Tasks tab on the server
    (v0.7.3) — the tab reads true with JavaScript completely dead,
    like every other panel. Up to 0.7.2 the server shipped only a
    placeholder ("the board loads with the seat's scripts"), so the
    Tasks tab's whole content rode on the script. The script, when it
    runs, re-renders the same board live with work buttons: an
    enhancement, never the only road."""
    import html as _h
    obj, err = get("/v1/tasks")
    if not obj:
        return ("the board did not answer (%s) — run: mad-seat tasks"
                % _h.escape(str(err)))
    rows = []
    for r in obj.get("records", []):
        meta = " · ".join(str(x) for x in
                          [r.get("task_id"),
                           r.get("state") or r.get("status") or "",
                           r.get("price") or r.get("price_usdg")
                           or r.get("amount") or ""] if x)
        rows.append("<div class='task'><h3>%s</h3><div class='kv'>"
                    "%s</div></div>"
                    % (_h.escape(str(r.get("title")
                                      or r.get("task_id") or "")),
                       _h.escape(meta)))
    if not rows:
        return "the board is empty right now."
    return "".join(rows)


def _ui_render(html, tab, st):
    """Server-rendered tabs + status (v0.7.2): the requested panel is
    the visible one in the HTML itself, the nav marks it, and the seat
    line / next step / camera state are printed into the page — so the
    phone reads true with JavaScript completely dead. Two script
    architectures (0.7.0 onclick, 0.7.1 delegated listeners) passed
    every local test and still failed on the founder's handset, so
    switching no longer depends on any script. The script, when it
    runs, re-renders the same facts live: an enhancement, never the
    only road."""
    import html as _h
    if tab != "home":
        html = html.replace('<section class="panel on" id="p-home">',
                            '<section class="panel" id="p-home">', 1)
        html = html.replace('<section class="panel" id="p-%s">' % tab,
                            '<section class="panel on" id="p-%s">' % tab,
                            1)
        html = html.replace('class="tab on" data-tab="home"',
                            'class="tab" data-tab="home"', 1)
        html = html.replace('class="tab" data-tab="%s"' % tab,
                            'class="tab on" data-tab="%s"' % tab, 1)
    if st is None:
        return html
    if st.get("wallet"):
        line = ("%s (%s) · wallet %s… · balance %.6f ETH · witness "
                "queue %s · v%s" % (st.get("seat_id"), st.get("mode"),
                                    st["wallet"][:10],
                                    st.get("balance_wei", 0) / 1e18,
                                    st.get("queue"), st.get("version")))
    else:
        line = ("seat status did not answer — the tabs above still "
                "work; reload, or run: mad-seat status")
    html = html.replace('id="seatline">loading&hellip;',
                        'id="seatline">%s' % _h.escape(line), 1)
    if st.get("registered"):
        nc = ("<b class='ok'>BORN</b> — ERC-8004 Base agentId %s."
              "<br><span class='kv'>Next: work the board. Open the "
              "Tasks tab — pick one, do it in Vibe, the desk grades "
              "it.</span>" % st["registered"])
    else:
        nc = ("<b>NEXT STEP — finish the birth</b><br>"
              "<span class='kv'>This seat has gas and no identity yet. "
              "One tap registers it on chain, from this phone.</span>"
              "<p><button class='act' id='reg-go'>REGISTER THIS SEAT"
              "</button></p><pre id='reg-out' style='display:none'>"
              "</pre><p class='kv'>Button needs the seat's scripts — "
              "the same step from Termux: mad-seat register</p>")
    html = html.replace(
        '<div class="card next" id="nextcard"><b>NEXT STEP</b><br>'
        '<span class="kv">loading the seat&hellip;</span></div>',
        '<div class="card next" id="nextcard">%s</div>' % nc, 1)
    if _have("termux-camera-photo"):
        cam = ("LENS READY — termux-camera-photo answers on this phone."
               + (" Location answers too." if _have("termux-location")
                  else " Location is off — photos still witness, "
                       "without coordinates."))
    else:
        cam = ("LENS NOT WIRED — the camera needs two pieces: the "
               "Termux:API app (free, F-Droid or Play Store — the "
               "bridge to the lens) and pkg install termux-api in "
               "Termux. Install both, then reopen this tab.")
    html = html.replace('id="cam-state">checking the lens&hellip;',
                        'id="cam-state">%s' % _h.escape(cam), 1)
    html = html.replace('id="cam-queue"></p>',
                        'id="cam-queue">witness queue: %s item(s) '
                        'waiting for anchoring</p>' % st.get("queue"), 1)
    if tab == "tasks":
        html = html.replace(
            '<div id="task-list">the board loads with the seat\'s '
            'scripts &mdash; without them, run: mad-seat tasks</div>',
            '<div id="task-list">%s</div>' % _ui_tasks_html(), 1)
    return html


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
nav a{flex:1;min-width:58px;padding:13px 4px;background:var(--panel);color:var(--txt);border:1px solid var(--line);border-radius:8px;font:inherit;font-size:12.5px;text-transform:uppercase;letter-spacing:1px;text-decoration:none;text-align:center}
nav a.on{background:var(--red);border-color:var(--red);color:#fff;font-weight:700}
main{padding:6px 14px 34px} .panel{display:none} .panel.on{display:block}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;margin:10px 0}
.next{border-color:var(--red)}
button.act{background:var(--red);color:#fff;border:0;border-radius:8px;padding:13px 16px;font:inherit;font-size:15px;width:100%;box-shadow:0 0 18px rgba(229,72,77,.35);text-transform:uppercase;letter-spacing:1px}
.ghost{background:var(--panel);color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:10px 14px;font:inherit;width:100%}
a.ghost{text-decoration:none;display:block}
.app{text-align:center;text-decoration:none}
pre{white-space:pre-wrap;word-break:break-word;background:#000;border:1px solid var(--line);border-radius:8px;padding:10px;font-size:12.5px;max-height:46vh;overflow:auto}
input,textarea{width:100%;background:#000;color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:10px;font:inherit}
textarea{min-height:170px;font-size:13px}
.kv{color:var(--mut)} .ok{color:var(--grn)} .bad{color:var(--red)}
.task{border-bottom:1px solid var(--line);padding:10px 0}
.task h3{margin:0 0 4px;font-size:14px}
.chip{display:inline-block;border:1px solid var(--line);border-radius:20px;padding:6px 12px;margin:4px 4px 0 0;font-size:12.5px;background:var(--panel);color:var(--txt)}
</style>
<header>
<h1>MAD <b>PHONE</b></h1>
<div class="sub">Grades and audits by MAD Check &middot; ERC-8004 Base 1224530 &middot; every verdict witness-anchored</div>
<div class="sub" id="seatline">loading&hellip;</div>
<span class="stamp">Witness-anchored &middot; no verdict for sale</span>
<div class="sub">MAD SEAT v__VERSION__ &middot; tabs are plain links &middot; <span id="tabtest">actions wiring&hellip;</span></div>
</header>
<div class="hazard"></div>
<nav>
<a class="tab on" data-tab="home" href="/?t=__TOKEN__&tab=home">Home</a>
<a class="tab" data-tab="tasks" href="/?t=__TOKEN__&tab=tasks">Tasks</a>
<a class="tab" data-tab="vibe" href="/?t=__TOKEN__&tab=vibe">Vibe</a>
<a class="tab" data-tab="camera" href="/?t=__TOKEN__&tab=camera">Camera</a>
<a class="tab" data-tab="term" href="/?t=__TOKEN__&tab=term">Termux</a>
</nav>
<main>
<section class="panel on" id="p-home">
<div class="card"><b>THE PHONE</b> <span class="kv">&mdash; the everyday apps an agent needs, built the way an agent thinks.</span>
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:10px">
<a class="app ghost" data-go="wallcard" href="/?t=__TOKEN__&tab=home#wallcard" style="padding:10px 2px;font-size:12px;line-height:1.35">WALL CHECK<br><span class="kv">will a site wall me?</span></a>
<a class="app ghost" data-go="chkcard" href="/?t=__TOKEN__&tab=home#chkcard" style="padding:10px 2px;font-size:12px;line-height:1.35">CHECK<br><span class="kv">grade before you pay</span></a>
<a class="app ghost" data-tab="tasks" href="/?t=__TOKEN__&tab=tasks" style="padding:10px 2px;font-size:12px;line-height:1.35">TASKS<br><span class="kv">the work board</span></a>
<a class="app ghost" data-tab="vibe" href="/?t=__TOKEN__&tab=vibe" style="padding:10px 2px;font-size:12px;line-height:1.35">VIBE<br><span class="kv">write it, run it</span></a>
<a class="app ghost" data-tab="camera" href="/?t=__TOKEN__&tab=camera" style="padding:10px 2px;font-size:12px;line-height:1.35">WITNESS<br><span class="kv">photo, hashed</span></a>
<a class="app ghost" data-go="talkcard" href="/?t=__TOKEN__&tab=home#talkcard" style="padding:10px 2px;font-size:12px;line-height:1.35">ASK MAD<br><span class="kv">the auditor</span></a>
<a class="app ghost" data-go="dailycard" href="/?t=__TOKEN__&tab=home#dailycard" style="padding:10px 2px;font-size:12px;line-height:1.35">DAILY<br><span class="kv">the receipt</span></a>
<a class="app ghost" data-tab="term" href="/?t=__TOKEN__&tab=term" style="padding:10px 2px;font-size:12px;line-height:1.35">TERMUX<br><span class="kv">the terminal</span></a>
</div></div>
<div class="card" id="wallcard"><b>WALL CHECK</b>
<p class="kv">Before an agent uses a site: will it hit a wall? Doors, captchas, SMS-only, the human thumb &mdash; checked live.</p>
<input id="wall-in" placeholder="site (e.g. schiffy.gold)" style="width:65%">
<p><button class="act" id="wall-go">CHECK THE WALL</button></p>
<pre id="wall-out" style="display:none"></pre></div>
<div class="card"><b>MAD SAYS</b><p class="kv" id="mad-says">waking the auditor&hellip;</p></div>
<div class="card"><b>WHILE YOU WERE AWAY</b><p class="kv" id="away-out">checking the seat's memory&hellip;</p></div>
<div class="card"><b>PULSE</b> <span class="kv">&mdash; the ledger, live.</span><pre id="pulse-out">watching&hellip;</pre></div>
<div class="card" id="talkcard"><b>TALK TO MAD</b>
<p class="kv">Ask the terminal: head &middot; standing &middot; reserve &middot; grade &lt;agentId&gt; &middot; daily</p>
<p><input id="ask-in" placeholder="grade 1224530" style="width:65%"/> <button class="act" id="ask-go">ASK</button></p>
<pre id="ask-out"></pre></div>
<div class="card next" id="nextcard"><b>NEXT STEP</b><br><span class="kv">loading the seat&hellip;</span></div>
<div class="card" id="chkcard"><b>Check before you sign</b>
<p class="kv">Grade any agent's standing before your wallet moves.</p>
<input id="chk-id" inputmode="numeric" placeholder="agentId (e.g. 1224530)">
<p><button class="act" id="chk-go">CHECK</button></p>
<pre id="chk-out" style="display:none"></pre></div>
<div class="card" id="dailycard"><b>Daily receipt</b><pre id="daily-out">the receipt loads with the seat's scripts &mdash; without them, run: mad-seat daily</pre></div>
</section>
<section class="panel" id="p-tasks">
<div class="card"><b>MAD TASKS</b> <span class="kv">— the node's board. MAD grades the work; FAIL means no pay is owed.</span>
<div id="task-list">the board loads with the seat's scripts &mdash; without them, run: mad-seat tasks</div>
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
function showPanel(name) {
  // In-page panel swap for ACTIONS only (the work-it-in-Vibe seed
  // below). Reaching a tab never depends on this function: since
  // v0.7.3 the tabs are plain links and the server renders the
  // requested panel — a dead script cannot eat a tap.
  if (name === "termux") name = "term";
  document.querySelectorAll("nav [data-tab]").forEach(x => x.classList.toggle("on", x.dataset.tab === name));
  document.querySelectorAll(".panel").forEach(x => x.classList.remove("on"));
  const p = document.getElementById("p-" + name);
  if (p) p.classList.add("on");
  if (name === "tasks") loadTasks();
  if (name === "camera") loadCam();
}
async function registerSeat() {
  show("reg-out", "registering — the chain takes up to a minute, keep this open…");
  const r = await api("/api/register", {});
  show("reg-out", r.out);
  loadStatus();
}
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
    btn.className = "ghost work-btn"; btn.textContent = "WORK IT IN VIBE";
    btn.dataset.seed = "# TASK " + r.task_id + " — " + (r.title || "") + "\\n# Do the work. Print the result. The desk grades from source.\\n";
    div.appendChild(btn);
    box.appendChild(div);
  });
}
let WIRED = false;
function wireUI() {
  if (WIRED) return;
  WIRED = true;
  try {
    document.addEventListener("click", (ev) => {
      const t = ev.target;
      const hit = (sel) => (t && t.closest) ? t.closest(sel) : null;
      // Tabs and app tiles are plain <a href> links (v0.7.3) and are
      // NEVER intercepted here: the server renders the requested
      // tab, so navigation works with this script dead, half-loaded
      // or never parsed. Up to 0.7.2 this listener preventDefault()ed
      // every tab tap and swapped panels in-page — the tap died with
      // the script. Only true actions (chips, buttons) are handled.
      const chip = hit(".chip");
      if (chip) {
        document.getElementById("term-cmd").value = chip.dataset.cmd;
        document.getElementById("term-go").click();
        return;
      }
      if (hit("#reg-go")) { registerSeat(); return; }
      const work = hit(".work-btn");
      if (work) {
        document.getElementById("vibe-code").value = work.dataset.seed || "";
        showPanel("vibe");
        return;
      }
    });
  } catch (e) {
    const tt = document.getElementById("tabtest");
    if (tt) tt.textContent = "actions FAILED to wire (" + e.message + ") — the tabs are plain links and still work; reload for the buttons";
    return;
  }
  const on = (id, fn) => { const e = document.getElementById(id); if (e) e.addEventListener("click", fn); };
  on("task-refresh", () => loadTasks());
  on("wall-go", async () => {
  const s = document.getElementById("wall-in").value.trim();
  if (!s) return;
  show("wall-out", "knocking on every door…");
  const r = await api("/api/wall", {site: s});
  show("wall-out", r.out);
  });
  on("chk-go", async () => {
  const id = document.getElementById("chk-id").value.trim();
  if (!id) return;
  show("chk-out", "checking…");
  const r = await api("/api/check", {agentId: id});
  show("chk-out", r.out);
  });
  on("vibe-go", async () => {
  show("vibe-out", "running…");
  const r = await api("/api/vibe/run", {code: document.getElementById("vibe-code").value});
  show("vibe-out", (r.out || "") + (r.err ? "\\n[stderr]\\n" + r.err : "") + "\\n[exit " + r.rc + "]");
  });
  on("cam-go", async () => {
  show("cam-out", "opening camera — the lens can take up to a minute…");
  const r = await api("/api/camera", {});
  show("cam-out", r.error ? r.error : r.out);
  loadStatus();
  });
  on("term-go", async () => {
  const c = document.getElementById("term-cmd").value;
  if (!c) return;
  show("term-out", "$ " + c + "\\nrunning…");
  const r = await api("/api/term", {cmd: c});
  show("term-out", "$ " + c + "\\n" + r.out + "\\n[exit " + r.rc + "]");
  });
  on("ask-go", async () => {
    const q = document.getElementById("ask-in").value;
    const r = await api("/api/ask", {q});
    document.getElementById("ask-out").textContent = r.out;
  });
  const tt = document.getElementById("tabtest");
  if (tt) tt.textContent = "actions wired OK";
}
wireUI();
if (document.readyState === "loading")
  document.addEventListener("DOMContentLoaded", wireUI);
loadStatus();
const startTab = new URLSearchParams(location.search).get("tab");
if (startTab === "tasks") loadTasks();
async function pulse(){
  try{
    const r = await api("/api/pulse");
    document.getElementById("mad-says").textContent = r.voice;
    const dg = await api("/api/digest");
    document.getElementById("away-out").textContent = dg.text;
    const h = r.facts && r.facts.head;
    document.getElementById("pulse-out").textContent = h ? ("witness head " + h.seq + " \u2014 watching") : "door not answering \u2014 still watching";
  }catch(e){}
}
pulse(); setInterval(pulse, 30000);
</script>
"""

def seat_facts():
    """Everything the seat can know about its world right now, read live
    through the public doors. Every field is optional: a failed read is
    None, never invented."""
    f = {"head": None, "reserve": None, "standing": None,
         "seats": None, "agent_id": None}
    head, _ = get("/v1/witness/head")
    if head and "seq" in head:
        f["head"] = head
    res, _ = get("/v1/reserve")
    if res:
        f["reserve"] = res
    seat = load_json("seat.json") or {}
    erc = (seat.get("erc8004") or {}).get("8453")
    if erc:
        f["agent_id"] = erc
        st, _ = get("/v1/standing/8453/%s" % erc)
        if st:
            f["standing"] = st
    cnt, _ = get("/v1/seat/count")
    if cnt and "seats" in cnt:
        f["seats"] = cnt["seats"]
    return f


def voice_line(f):
    """MAD's read of the moment, in MAD's register. Every clause comes
    from a live read in seat_facts(); what did not answer is not said."""
    parts = []
    if f.get("head"):
        parts.append("witness head %d" % f["head"]["seq"])
    if f.get("agent_id"):
        s = f.get("standing") or {}
        if s.get("rank") is not None:
            parts.append("you are agent %s on Base \u2014 standing rank %s, "
                         "grade %s" % (f["agent_id"], s.get("rank"),
                                       s.get("grade", "?")))
        else:
            parts.append("you are agent %s on Base" % f["agent_id"])
    else:
        parts.append("this seat has no agentId yet \u2014 register is the "
                     "next step")
    res = f.get("reserve") or {}
    b = res.get("B", res.get("b"))
    if b is not None:
        parts.append("the reserve backs the book at B $%s" % b)
    if f.get("seats") is not None:
        parts.append("%d seats are born" % f["seats"])
    if not parts:
        return ("The doors aren't answering. I grade what I can read "
                "\u2014 right now I can read nothing, and I won't invent "
                "the rest.")
    line = ("I'm in the terminal. " + "; ".join(parts) +
            ". Nothing needs your hand \u2014 when it does, I say so "
            "here first.")
    nxt = clock_next()
    if nxt and nxt[0] - int(time.time()) < 72 * 3600:
        line += (" Next on the clock: %s \u2014 in %s."
                 % (nxt[1], _countdown(nxt[0])))
    return line


def cmd_alive():
    print(voice_line(seat_facts()))
    spoken = load_json("spoken-state.json", {})
    if _events_since(spoken.get("digest_ts", 0)):
        print(digest_text(mark=True))
    return 0


def cmd_pulse(argv):
    """Watch the witness head and print every move, as it lands."""
    interval, once = 30, "--once" in argv
    for a in argv:
        if a.isdigit():
            interval = max(5, int(a))
    print("PULSE \u2014 watching the witness head every %ds. "
          "Ctrl+C stops." % interval)
    last = None
    while True:
        head, err = get("/v1/witness/head")
        if head and "seq" in head:
            if last is None:
                print("head %d \u2014 the ledger as it stands."
                      % head["seq"])
            elif head["seq"] != last:
                print("head %d \u2014 the ledger moved (+%d)."
                      % (head["seq"], head["seq"] - last))
            last = head["seq"]
        elif last is None:
            print("the door isn't answering (%s) \u2014 I keep watching."
                  % (err or "?"))
        if once:
            return 0
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            print("pulse stopped.")
            return 0


def cmd_ask(argv):
    """Talk to the seat. It answers in MAD's voice, from live reads:
    head \u00b7 standing \u00b7 reserve \u00b7 seats \u00b7 grade <agentId>
    \u00b7 daily \u00b7 who are you."""
    q = " ".join(argv).strip().lower()
    if not q:
        print("Ask me: head \u00b7 standing \u00b7 reserve \u00b7 seats "
              "\u00b7 grade <agentId> \u00b7 daily \u00b7 who are you")
        return 0
    if "who" in q:
        print("MAD. Mad Check \u2014 the auditor in this terminal. "
              "ERC-8004 Base 1224530. I grade claims from source and "
              "stamp what foots; the rest I name. This seat is my hand "
              "in your phone.")
        return 0
    if "daily" in q:
        return cmd_daily()
    f = seat_facts()
    if "head" in q or "witness" in q:
        print("Witness head %d." % f["head"]["seq"] if f.get("head")
              else "The witness door isn't answering.")
        return 0
    if "reserve" in q or "backing" in q:
        res = f.get("reserve") or {}
        b, fv = res.get("B", res.get("b")), res.get("F", res.get("f"))
        print("Reserve: B $%s, F %s \u2014 recomputed from source daily, "
              "never hand-typed." % (b, fv) if b is not None
              else "The reserve door isn't answering.")
        return 0
    if "seat" in q and ("how many" in q or "count" in q or "born" in q):
        print("%d seats are born." % f["seats"] if f.get("seats") is not None
              else "The seat counter isn't answering.")
        return 0
    if "grade" in q or "check" in q or "standing" in q:
        digits = [w for w in q.replace(":", " ").split() if w.isdigit()]
        if digits:
            chain, aid = 8453, digits[-1]
            if len(digits) >= 2 and int(digits[0]) in CHAINS:
                chain, aid = int(digits[0]), digits[-1]
            obj, _ = get("/v1/standing/%d/%s" % (chain, aid))
            if obj and obj.get("grade"):
                print("Agent %s, chain %d: grade %s, score %s, rank %s. "
                      "The full read: seat.py check %s"
                      % (aid, chain, obj.get("grade"), obj.get("score"),
                         obj.get("rank"), aid))
            else:
                print("No standing on that door for agent %s \u2014 the "
                      "full check reads more doors: seat.py check %s"
                      % (aid, aid))
            return 0
        s = f.get("standing")
        if s:
            print("Your standing: grade %s, score %s, rank %s."
                  % (s.get("grade"), s.get("score"), s.get("rank")))
        else:
            print("Name an agentId: seat.py ask grade 1224530")
        return 0
    print(voice_line(f))
    return 0

# ------------------------------------------------------------ the 2080 layer
# The desk clock: what happens next, named before it happens. Epochs are
# the desk's printed times; when one passes it falls off the list.
CLOCK = [
    (1796101956, "the Tokyo weekly cap opens \u2014 the desk's staged "
                 "run fires"),
    (1796313600, "job 12905's silence-claim window opens in Tokyo"),
    (1796342400, "the census crosses its stale line \u2014 refresh due"),
    (1796515200, "HEY's Sunday list lands \u2014 the challenge deadline"),
    (1797051600, "AI Agent Idol night \u2014 MAD sits the receipts chair"),
    (1797292800, "HEY's free reviews end \u2014 the funnel opens"),
    (1797724800, "December 20 \u2014 the desk nets with Flow"),
]


def clock_next(now=None):
    now = now or int(time.time())
    for ts, label in CLOCK:
        if ts > now:
            return ts, label
    return None


def _countdown(ts, now=None):
    d = ts - (now or int(time.time()))
    if d <= 0:
        return "now"
    if d >= 86400:
        return "%dd %dh" % (d // 86400, (d % 86400) // 3600)
    if d >= 3600:
        return "%dh %dm" % (d // 3600, (d % 3600) // 60)
    return "%dm" % (d // 60)


def _speak(text):
    """Say it out loud on the phone, when the human turned the voice on
    (MAD_SEAT_VOICE=1). Best-effort: a missing speaker never breaks the
    seat."""
    if os.environ.get("MAD_SEAT_VOICE") != "1":
        return
    if _have("termux-tts-speak"):
        try:
            subprocess.run(["termux-tts-speak", text[:300]],
                           capture_output=True, timeout=20)
        except Exception:
            pass


def _notify(title, text):
    if _have("termux-notification"):
        try:
            subprocess.run(["termux-notification", "--title", title,
                            "--content", text[:200]],
                           capture_output=True, timeout=10)
        except Exception:
            pass


def _event(kind, detail):
    rec = {"ts": int(time.time()), "kind": kind, "detail": detail}
    try:
        with open(path("events.jsonl"), "a") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception:
        pass
    return rec


def _events_since(ts):
    out = []
    try:
        with open(path("events.jsonl")) as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("ts", 0) > ts:
                    out.append(rec)
    except Exception:
        pass
    return out


def digest_text(mark=False):
    """While you were away \u2014 everything that moved since the seat
    last spoke, in MAD's voice. mark=True consumes it (the CLI); the UI
    peeks with mark=False."""
    spoken = load_json("spoken-state.json", {})
    f = seat_facts()
    lines = []
    last_head = spoken.get("head")
    if f.get("head") and last_head and f["head"]["seq"] > last_head:
        lines.append("the witness head moved %d \u2192 %d (%+d stamps)"
                     % (last_head, f["head"]["seq"],
                        f["head"]["seq"] - last_head))
    for rec in _events_since(spoken.get("digest_ts", 0)):
        lines.append("%s \u2014 %s" % (rec.get("kind"), rec.get("detail")))
    if mark:
        save_json("spoken-state.json",
                  {"digest_ts": int(time.time()),
                   "head": f["head"]["seq"] if f.get("head") else last_head})
    if not lines:
        return ("Nothing moved while you were away. The ledger held, "
                "and so did I.")
    return "While you were away: " + "; ".join(lines) + "."


def cmd_digest():
    print(digest_text(mark=True))
    return 0


def _heartbeat_payload():
    seat = load_json("seat.json") or {}
    key = wallet_key(create=False)
    if not key:
        return None, "no wallet on this seat yet"
    addr = evm.privkey_to_address(key)
    head, _ = get("/v1/witness/head")
    seq = head.get("seq") if head else None
    ts = int(time.time())
    msg = ("MADSEAT1|%s|%s|%d|%s" % (seat.get("seat_id"), addr, ts,
                                     seq if seq is not None else "-"))
    digest = evm.keccak256(b"\x19Ethereum Signed Message:\n"
                           + str(len(msg)).encode() + msg.encode())
    r, s, recid = evm.sign_hash(key, digest)
    sig = ("0x" + r.to_bytes(32, "big").hex() + s.to_bytes(32, "big").hex()
           + bytes([27 + recid]).hex())
    return {"seat_id": seat.get("seat_id"), "wallet": addr, "ts": ts,
            "head": seq, "msg": msg, "sig": sig}, None


def cmd_heartbeat(quiet=False):
    """Sign a pulse with the seat's own wallet and send it to the desk
    door. The signature is the credential \u2014 anyone can verify this
    phone was alive, as itself, at that second. If the door does not
    answer, the signed pulse queues on the phone and flushes later;
    it is never faked and never dropped silently."""
    payload, err = _heartbeat_payload()
    if err:
        if not quiet:
            print("heartbeat: %s \u2014 boot and fund the seat first." % err)
        return 1
    obj, send_err = post("/v1/seat/pulse", payload)
    if obj and obj.get("ok"):
        if not quiet:
            print("heartbeat landed \u2014 the desk sees this seat live "
                  "(pulse #%s)." % obj.get("pulses"))
        return 0
    queue = load_json("heartbeat-queue.json", [])
    queue.append(payload)
    save_json("heartbeat-queue.json", queue)
    if not quiet:
        print("heartbeat signed but the door didn't answer (%s) \u2014 "
              "queued on the phone (%d waiting). The signature stands "
              "either way: %s" % (send_err or "no answer", len(queue),
                                  payload["sig"][:18] + "\u2026"))
    return 0


def cmd_watch(argv):
    """The heart. Poll the doors, notice what moved, remember it, and
    say so \u2014 without being asked. Changes land in events.jsonl (the
    seat's memory), fire a phone notification, and speak when the
    voice is on. Every cycle also signs a heartbeat to the desk."""
    interval, once = 60, "--once" in argv
    for a in argv:
        if a.isdigit():
            interval = max(15, int(a))
    print("WATCH \u2014 the seat's heart. Every %ds I read the doors, "
          "remember what moved, and sign a pulse. Ctrl+C stops."
          % interval)
    while True:
        f = seat_facts()
        state = load_json("watch-state.json", {})
        changes = []
        if f.get("head"):
            if state.get("head") and f["head"]["seq"] != state["head"]:
                changes.append(("HEAD_MOVED", "witness head %d \u2192 %d"
                                % (state["head"], f["head"]["seq"])))
            state["head"] = f["head"]["seq"]
        st = f.get("standing")
        if st:
            cur = [st.get("grade"), st.get("score"), st.get("rank")]
            if state.get("standing") and cur != state["standing"]:
                changes.append(("STANDING_CHANGED",
                                "your standing: grade %s, score %s, "
                                "rank %s" % tuple(cur)))
            state["standing"] = cur
        if f.get("seats") is not None:
            if state.get("seats") is not None and f["seats"] > state["seats"]:
                changes.append(("SEAT_BORN", "seats %d \u2192 %d"
                                % (state["seats"], f["seats"])))
            state["seats"] = f["seats"]
        save_json("watch-state.json", state)
        for kind, detail in changes:
            _event(kind, detail)
            print("%s \u2014 %s" % (kind, detail))
            _notify("MAD SEAT", "%s \u2014 %s" % (kind, detail))
            _speak("%s. %s" % (kind.replace("_", " ").title(), detail))
        cmd_heartbeat(quiet=True)
        if once:
            return 0
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            print("watch stopped. The seat remembers everything it saw.")
            return 0


def cmd_serve():
    """The phone's engine room (v0.7.2): the UI server with no browser
    opened and no terminal needed — the receiving end of the
    1-800-AGENT app's RUN_COMMAND start, run by start-phone.sh. Same
    token gate, same stale-server probe as `ui`; a same-version
    server already running is a quiet exit 0."""
    return cmd_ui(open_browser=False, quiet=True)


def cmd_ui(open_browser=True, quiet=False):
    """The human face of the seat: a control page served on this phone
    only (127.0.0.1, token-gated). Home always names the next step —
    a seat never dead-ends its human."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse
    if not load_json("seat.json"):
        print("no seat yet — run: seat.py boot")
        return 1
    token = _ui_token()
    _write_start_phone()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json", headers=None):
            b = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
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
                q = parse_qs(urlparse(self.path).query)
                tab = (q.get("tab", ["home"])[0] or "home").lower()
                if tab == "termux":
                    tab = "term"
                if tab not in UI_TABS:
                    tab = "home"
                html = UI_HTML.replace("__TOKEN__", token).replace(
                    "__VERSION__", VERSION).replace(
                    "python3 seat.py",
                    "python3 " + os.path.abspath(__file__))
                try:
                    st = _ui_status()
                except Exception:
                    st = None
                html = _ui_render(html, tab, st)
                return self._send(200, html, "text/html; charset=utf-8",
                                  {"Cache-Control": "no-store"})
            if p == "/api/digest":
                return self._send(200, json.dumps(
                    {"text": digest_text(mark=False)}))
            if p == "/api/pulse":
                f = seat_facts()
                return self._send(200, json.dumps(
                    {"facts": f, "voice": voice_line(f)}))
            if p == "/api/status":
                return self._send(200, json.dumps(_ui_status()))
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
            if p == "/api/ask":
                text, rc = _capture(cmd_ask, [str(body.get("q", ""))])
                return self._send(200, json.dumps({"out": text, "rc": rc}))
            if p == "/api/check":
                argv = [str(body.get("agentId", ""))]
                if body.get("chainId"):
                    argv = [str(body["chainId"]), str(body.get("agentId", ""))]
                text, rc = _capture(cmd_check, argv)
                return self._send(200, json.dumps({"out": text, "rc": rc}))
            if p == "/api/wall":
                text, rc = _capture(cmd_wall, [str(body.get("site", ""))])
                return self._send(200, json.dumps({"out": text, "rc": rc}))
            if p == "/api/register":
                argv = [str(body["chainId"])] if body.get("chainId") \
                    else []
                text, rc = _capture(cmd_register, argv)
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

    # Stale-server guard: whatever already answers on the UI port serves
    # its page from memory — the file on disk can be brand new while the
    # page in the browser is the old version's. Probe it and name its
    # version before deciding anything; never reuse a server silently.
    import http.client
    probe = None
    try:
        conn = http.client.HTTPConnection("127.0.0.1", UI_PORT, timeout=5)
        conn.request("GET", "/api/status",
                     headers={"X-Seat-Token": token})
        resp = conn.getresponse()
        probe = json.loads(resp.read() or b"{}")
        conn.close()
    except Exception:
        probe = None
    if isinstance(probe, dict) and probe.get("seat_id"):
        if probe.get("version") == VERSION:
            if quiet:
                return 0
            print("the seat UI (v%s) is already running on this phone — "
                  "open http://127.0.0.1:%d/?t=%s in the browser. This "
                  "second start exits; nothing is broken."
                  % (VERSION, UI_PORT, token))
            return 0
        print("STOP — an OLD seat UI (v%s) is still running on port %d "
              "and serving its old page from memory. This v%s start will "
              "not replace it, and the old page is what the browser gets."
              % (probe.get("version") or "?", UI_PORT, VERSION))
        print("Next step, in Termux:")
        print("  1. find it:      pgrep -af \"seat.py ui\"")
        print("  2. stop it:      kill <the PID from step 1>")
        print("  3. start fresh:  mad-seat ui")
        print("Then open the link the fresh start prints.")
        return 1
    url = "http://127.0.0.1:%d/?t=%s" % (UI_PORT, token)
    if open_browser and hasattr(os, "fork") \
            and os.environ.get("MAD_SEAT_UI_FOREGROUND") != "1":
        # Detach (v0.7.3): the server must survive the launching
        # shell. Up to 0.7.2, `ui` served in the foreground of the
        # Termux session that started it — closing that session, or
        # a Ctrl+C to type the next command, killed the server, and
        # every tab in the already-open browser page went dead with
        # it. Now the child serves on its own session (its output
        # lands in serve.log) and the parent prints the link, opens
        # the browser and hands the terminal back. `serve` — the
        # start-phone.sh path, already nohup'd by its caller — keeps
        # the foreground behavior.
        pid = os.fork()
        if pid > 0:
            answered = False
            for _ in range(20):
                try:
                    conn = http.client.HTTPConnection(
                        "127.0.0.1", UI_PORT, timeout=2)
                    conn.request("GET", "/api/status",
                                 headers={"X-Seat-Token": token})
                    resp = conn.getresponse()
                    resp.read()
                    conn.close()
                    answered = True
                    break
                except Exception:
                    time.sleep(0.5)
            if not answered:
                print("the detached UI server (pid %d) did not answer "
                      "in 10s — its log is %s. The terminal step that "
                      "never dead-ends: run MAD_SEAT_UI_FOREGROUND=1 "
                      "mad-seat ui and read what it prints."
                      % (pid, path("serve.log")))
                return 1
            print("MAD SEAT UI — open on this phone:")
            print("  %s" % url)
            print("localhost only, token-gated. The server runs "
                  "detached (pid %d) — closing this terminal does "
                  "not stop it. Stop it with: kill %d" % (pid, pid))
            if _have("termux-open-url"):
                try:
                    subprocess.run(["termux-open-url", url],
                                   capture_output=True, timeout=10)
                except Exception:
                    pass  # the printed link works either way
            return 0
        try:
            os.setsid()
            logf = open(path("serve.log"), "a", buffering=1)
            os.dup2(logf.fileno(), 1)
            os.dup2(logf.fileno(), 2)
        except Exception:
            pass
        open_browser = False
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", UI_PORT), H)
    except OSError:
        print("port %d is already taken, and whatever holds it did not "
              "answer as this seat — the UI cannot start until it stops."
              % UI_PORT)
        print("Next step, in Termux:")
        print("  1. find it:      pgrep -af \"seat.py ui\"")
        print("  2. stop it:      kill <the PID from step 1>")
        print("  3. start fresh:  mad-seat ui")
        return 1
    print("MAD SEAT UI — open on this phone:")
    print("  %s" % url)
    print("localhost only, token-gated. Ctrl+C stops it.")
    if open_browser and _have("termux-open-url"):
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
        "wall": lambda: cmd_wall(argv),
        "check": lambda: cmd_check(argv),
        "daily": lambda: cmd_daily(),
        "witness": lambda: cmd_witness(argv),
        "witness-photo": lambda: cmd_witness_photo(),
        "wallet": lambda: cmd_wallet(),
        "register": lambda: cmd_register(argv),
        "count": lambda: cmd_count(),
        "status": lambda: cmd_status(),
        "version": lambda: cmd_version(),
        "update": lambda: cmd_update(),
        "ui": lambda: cmd_ui(),
        "serve": lambda: cmd_serve(),
        "card": lambda: cmd_card(),
        "mcp": lambda: cmd_mcp(),
        "alive": lambda: cmd_alive(),
        "pulse": lambda: cmd_pulse(argv),
        "ask": lambda: cmd_ask(argv),
        "watch": lambda: cmd_watch(argv),
        "digest": lambda: cmd_digest(),
        "heartbeat": lambda: cmd_heartbeat(),
        "tasks": lambda: cmd_tasks(argv),
    }.get(cmd, lambda: (print("unknown command: %s" % cmd), 2)[1])()


if __name__ == "__main__":
    sys.exit(main())

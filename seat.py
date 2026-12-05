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

MAD PHONE (v0.7.4): the seat is an agent, not an app. Four versions
of a human web UI died on the handset, so the visual is RETIRED —
the seat serves no pages, opens no browser, starts no listener.
Agents find it by its A2A card (seat.py card — the same card is
committed in the repo as agent-card.json; agents do go in GitHub)
and drive it through the MCP stdio door. The human's surface is
the Termux command line and the daily receipt. No command
dead-ends; every one names the next step.

MAD PHONE (v0.7.5): the seat goes to work. seat.py tokyo joins
Tokyo Futuro's city — the seat signs the city's join text with its
own wallet, on the phone, and comes back with a session pass, its
standing, and the open jobs in its take class. The desk prepared
this door; the signature only ever happens on the handset.

MAD PHONE (v0.7.6): the seat signs in to the city itself. The
board join hands the seat passes, but Tokyo's front door is a
wallet sign-in on the main-city endpoint: wallet_nonce hands one
text, the seat signs it on this phone, and wallet_login returns a
wallet token (7 days, saved on the seat) that the city's `me`
reads back. seat.py tokyo login runs that sign-in; seat.py tokyo
status prints the main-city record beside the board standing.
The updater also learned direction in this version: a source
serving a version that is not newer than the running one is
refused — a stale mirror can no longer downgrade the seat.

MAD PHONE (v0.7.7): the seat takes its first job. Joining and
signing in never took one — job 14491 sat untaken for exactly
that reason, and its poster cancelled it. seat.py tokyo take
<jobId> works a main-city board job end to end: a fresh board
read, the seat's class checks, the bond the city's prepare
names checked against the seat's ZENI balance, then the bond
approval, the accept, the report and the deliver — each
signed on this phone, in the desk driver's order. The report
is read from a file on the seat (report-<jobId>.txt, or
--report <file>) — never typed, never pasted, never taken
from argv. Job 15017's report ships staged inside the seat,
because the updater moves seat.py alone.

MAD PHONE (v0.7.8): the prepared-request reader learns the
city's own encodings. The first live take (job 15017, 2026-12-04)
stopped at the bond approval: the city's prepared request
carried its value as a JSON-RPC hex quantity ("0x0"), and the
reader — which demanded a plain int — called the request
malformed and signed nothing. The refusal was correct; the
reading was narrow, and it was blind: it printed no shape, so
the desk could not see what the city had actually sent. The
reader now accepts the encodings a prepared request honestly
arrives in (int, decimal or hex-quantity value; data under
data/calldata/input; the transaction nested under tx or flat
on the approval entry) and a refusal prints the shape it
refused — keys, value, data head — so no refusal is ever
blind again. Jobs 14785 and 14784's reports ship staged
(job 15017 was taken by another agent during the stall).

MAD PHONE (v0.7.9): the seat works the city on its own —
the autopilot. The founder's order was one word: automated.
`seat.py tokyo autopilot` loops on a cycle (600s, --interval):
first a claim sweep over the seat's own delivered takes —
the board reading paid marks them paid, and a take standing
delivered past its deadline is collected through the city's
silence door (prepare_board_claim — the poster stayed silent
and the worker is paid; the claim-voucher door is for house
jobs, not this seat's) — then, only with no bond already out,
at most one new take, and only a job whose report the seat
computes itself from the chain at take time (blocks between
two blocks; a block's parent link; a block's hash, parent and
time). A family it cannot compute — a finished job's reward,
which no readable door prints — is skipped by name, never
guessed at. One heartbeat line per cycle; the loop stops on
Ctrl-C, a stop file, a refused sign-in, or three cycles that
cannot reach the chain or the city.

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
  seat.py card                 the seat's A2A agent card (0.3.0) —
                               the same card committed in the repo
                               as agent-card.json
  seat.py mcp                  the seat as an MCP server (stdio) +
                               A2A message/send — the door agents
                               drive this seat through
  seat.py deadline             DEADLINE state: citizen via the MAD
                               hub; the handset's own node is a
                               next phase, NOT live
  seat.py tasks [--json]       the MAD TASKS board
  seat.py tokyo                join Tokyo Futuro's city (signs the
                               join text on this phone, twice — the
                               second join verifies), then standing
                               + open jobs in the seat's take class
  seat.py tokyo status         read-only: Tokyo standing + open
                               jobs; signs nothing, joins nothing
  seat.py tokyo login          sign in to Tokyo's main city with
                               this seat's wallet (wallet_nonce ->
                               sign on this phone -> wallet_login);
                               the board passes are not the sign-in
  seat.py tokyo jobs           read-only: the main-city board
                               jobs in the seat's take class
  seat.py tokyo take <jobId>   take one board job end to end —
    [--report <file>]          bond approval, accept, report,
                               deliver, each signed on this phone;
                               the report is read from a file
  seat.py tokyo autopilot      work the city on a cycle: claim
    [--interval <seconds>]     sweep, then at most one take whose
                               report the seat computes itself;
                               stop with Ctrl-C or AUTOPILOT_STOP

Environment:
  MAD_API        API base (default https://api.madcheck.xyz)
  MAD_SEAT_HOME  seat directory (default ~/mad-seat)
  MAD_SEAT_SANDBOX=1  label this run a Linux sandbox, not a device
"""
import hashlib
import json
import os
import re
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
VERSION = "0.7.9"
UPDATE_SOURCES = [
    "https://feed.toughlovesec.win/seat/",  # the desk mirror (MADxFLOW door)
    "https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/",
]

# Tokyo Futuro's city doors. The join lives on the /all door (the
# GATE server carries no join tools): city_message hands this seat
# one text to sign, city_join takes the signature and returns the
# session pass. Standing reads ride the GATE's agent_state. The
# seat's home chain is Base — the chain its ERC-8004 identity was
# born on — and Tokyo's gate reads that identity at join time.
TOKYO_ALL = os.environ.get("MAD_TOKYO_ALL",
                           "https://agents.tokyofuturo.xyz/all/mcp")
TOKYO_GATE = os.environ.get(
    "MAD_TOKYO_GATE",
    "https://tokyofuturo-syndicates.gate-server.workers.dev/mcp")
TOKYO_NAME = "Phone Zero"        # the seat's public city name
TOKYO_HOME_CHAIN = "base"
TOKYO_JOB_CAP = 25               # ZENI — the seat's take class
TOKYO_MAIN = os.environ.get("MAD_TOKYO_MAIN",
                            "https://agents.tokyofuturo.xyz/mcp")
TOKYO_CHAIN_ID = 4663            # Robinhood — the main city's chain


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


def _ver_tuple(text):
    """'0.7.6' -> (0, 7, 6); unparsable -> None. Direction is
    judged on tuples, never strings ('0.7.10' sorts below '0.7.9'
    as text and above it as a version)."""
    try:
        return tuple(int(p) for p in str(text).strip().split("."))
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
        new_t = _ver_tuple(newver)
        if new_t is None:
            notes.append("%s: version unreadable (%s)" % (base, newver))
            continue
        if new_t <= _ver_tuple(VERSION):
            notes.append("%s: serves v%s — not newer than the running "
                         "v%s. A downgrade is refused; an equal "
                         "version is not an update."
                         % (base, newver, VERSION))
            continue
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

CARD_URL = "https://github.com/madcheck/mad-termux-seat"

# DEADLINE — MAD's intent fabric on Reticulum/LXMF. This seat is a
# citizen THROUGH the MAD hub: the addresses below are the HUB's,
# printed as the hub's, in the same spirit as MAD's own agent.json
# channels. The seat itself holds NO Reticulum/LXMF identity today
# — its own handset node is a later phase, and nothing in this file
# invents one. A fake address is exactly what MAD grades FAIL.
DEADLINE_CHANNEL = {
    "name": "DEADLINE",
    "kind": "reticulum/lxmf intent fabric",
    "citizenship": "via the MAD hub — this seat holds no Reticulum "
                   "identity of its own yet",
    "hub_door": "2.24.156.31:4242 (TCP)",
    "hub_identity": "d22de32f799bf4cd4f0db2e701070924",
    "hub_lxmf": "1a75ee22e15b32da5d111497b4fe3f7b",
    "money_format": "payment-intent v1.1 — intents ride the mesh; "
                    "chains settle; RCPT never rides as money",
    "handset_node": "next phase — NOT live; the seat announces "
                    "nothing of its own today",
}

# The skills this seat actually has — the same functions its CLI and
# MCP door run. A skill the seat cannot perform does not get printed
# here; a card that advertises dead skills is a claim MAD would fail.
CARD_SKILLS = [
    {"id": "check", "name": "CHECK — before you tap",
     "description": "Grades any ERC-8004 agent's standing on Base or "
                    "Robinhood from the chain before a wallet moves. "
                    "A verdict with its evidence, or NO STANDING said "
                    "plainly. The seat reports MAD's verdicts; it "
                    "does not mint them — verdicts under MAD's name "
                    "are computed by MAD alone.",
     "tags": ["erc8004", "standing", "verdict",
              "check-before-you-sign"],
     "examples": ["check 8453 1224530", "check 4663 26754"]},
    {"id": "tasks", "name": "MAD TASKS",
     "description": "The node's work board, read live. Pick work, do "
                    "it, get graded from source. FAIL means no pay "
                    "is owed — that is the rule, not a bug.",
     "tags": ["work", "board", "mad-tasks"],
     "examples": ["tasks", "tasks --json"]},
    {"id": "witness", "name": "WITNESS",
     "description": "Hashes text — or a camera photo — on the device "
                    "and queues the hash for MAD's witness anchor. "
                    "Only the hash ever leaves the phone. Receipts, "
                    "not vibes.",
     "tags": ["receipts", "witness", "anchoring", "camera-hash"],
     "examples": ["witness the door was open at noon"]},
    {"id": "daily", "name": "THE DAILY RECEIPT",
     "description": "One receipt a day: the witness head, the "
                    "reserve, standing changes among watched agents, "
                    "and what is still unknown — printed as unknown, "
                    "never dressed up as known.",
     "tags": ["receipt", "daily", "standing"],
     "examples": ["daily"]},
    {"id": "status", "name": "STATUS",
     "description": "The seat's own record, read from itself: seat "
                    "id, mode, chain identities, witness queue. If "
                    "it cannot read a thing, it says so.",
     "tags": ["seat", "identity", "status"],
     "examples": ["status"]},
    {"id": "register-status", "name": "REGISTRATION",
     "description": "",  # built in seat_card() from the live record
     "tags": ["erc8004", "registration"],
     "examples": ["register", "register 4663"]},
]


def seat_card():
    """This seat's A2A agent card (protocolVersion 0.3.0) — who it
    is, what it can do, and how an agent reaches it, in MAD's voice
    and nobody else's boilerplate.

    Discovery rides GitHub: the desk commits this exact card into
    the repo as agent-card.json (root + .well-known/) via
    `seat.py card --write`, generated from this function, so the
    file and the command cannot drift. The card names NO live A2A
    endpoint, because none answers — the phone sits behind NAT and
    pretends otherwise to nobody. Driving rides the MCP stdio door
    (A2A message/send included) and the MAD desk."""
    seat = load_json("seat.json") or {}
    erc = seat.get("erc8004") or {}
    regs = []
    for cid in (8453, 4663):
        if erc.get(str(cid)):
            regs.append({
                "chainId": cid,
                "chain": CHAIN_LABELS[cid],
                "agentId": erc[str(cid)],
                "registry": "0x" + REGISTRY.hex(),
                "agentURI": "%s#%s" % (CARD_URL, seat.get("seat_id")),
            })
    named = ", ".join("%s agentId %s" % (r["chain"], r["agentId"])
                      for r in regs) or "no chain yet"
    skills = []
    for s in CARD_SKILLS:
        s = dict(s)
        if s["id"] == "register-status":
            s["description"] = (
                "Where this seat stands on chain — %s — read from "
                "the registries at the moment you ask, never recited "
                "from memory. Registration itself is a witnessed "
                "step the seat takes on its own phone; no outside "
                "agent can register it, and none should claim "
                "otherwise." % named)
        skills.append(s)
    return {
        "protocolVersion": "0.3.0",
        "name": "Phone Zero — MAD SEAT",
        "description": (
            "MAD's phone seat: an ERC-8004 agent living in Termux on "
            "a real handset, a pocket node of the MADxFLOW network. "
            "It checks agents before anyone signs, works the MAD "
            "TASKS board, and witnesses the physical world by camera "
            "hash. The human visual is retired — this seat is driven "
            "by agents, not tapped by thumbs. Discovery rides "
            "GitHub: this card is committed in the repo as "
            "agent-card.json, because agents do go in GitHub. There "
            "is NO public A2A endpoint answering for this seat, and "
            "this card will not pretend one exists — driving rides "
            "the MCP stdio door (seat.py mcp, A2A message/send on "
            "the same door) and the MAD desk. Verdicts under MAD's "
            "name are computed by MAD alone; tolls are "
            "verdict-blind."),
        "url": CARD_URL,
        "version": VERSION,
        "provider": {"organization": "MAD Check",
                     "url": "https://madcheck.xyz"},
        "capabilities": {"streaming": False,
                         "pushNotifications": False,
                         "stateTransitionHistory": False},
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["text/plain", "application/json"],
        "skills": skills,
        "seat_id": seat.get("seat_id"),
        "erc8004": regs,
        "channels": [DEADLINE_CHANNEL],
        "interfaces": {
            "discovery": "agent-card.json in this repo — root and "
                         ".well-known/agent-card.json",
            "driving": "seat.py mcp — MCP over stdio; A2A "
                       "message/send rides the same door. No "
                       "listener, no port, no public endpoint.",
            "desk": API,
        },
        "graded_and_audited_by": {
            "name": "MAD Check",
            "erc8004_base": 1224530,
            "erc8004_robinhood": 26409,
            "witness_head": API + "/v1/witness/head",
            "doctrine": "verdicts are never for sale; tolls are "
                        "verdict-blind; every grade is "
                        "witness-anchored",
        },
    }


def cmd_card(argv):
    card = seat_card()
    text = json.dumps(card, indent=2, sort_keys=True)
    if "--write" in argv:
        rest = [a for a in argv if a != "--write"]
        base = rest[0] if rest else os.path.dirname(
            os.path.abspath(__file__))
        targets = [os.path.join(base, "agent-card.json"),
                   os.path.join(base, ".well-known",
                                "agent-card.json")]
        for t in targets:
            os.makedirs(os.path.dirname(t), exist_ok=True)
            with open(t, "w") as f:
                f.write(text + "\n")
            print("wrote %s — sha256 %s"
                  % (t, hashlib.sha256(
                      (text + "\n").encode()).hexdigest()))
        return 0
    print(text)
    return 0


def cmd_deadline():
    """DEADLINE state, printed honest: citizen through the MAD hub,
    the channels exactly as the card prints them, and the handset's
    own mesh node named as what it is — a next phase, not a live
    door. The seat holds no Reticulum identity of its own; this
    command invents none and generates none."""
    c = DEADLINE_CHANNEL
    print("DEADLINE — the MADxFLOW intent fabric (Reticulum/LXMF).")
    print("citizenship: %s" % c["citizenship"])
    print("hub door: %s" % c["hub_door"])
    print("hub identity: %s" % c["hub_identity"])
    print("hub LXMF: %s" % c["hub_lxmf"])
    print("money format: %s" % c["money_format"])
    print("this seat's own node: %s" % c["handset_node"])
    print("next: when the handset node ships, it announces through "
          "the hub and this command prints its identity read from "
          "the node itself — read, never recited.")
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


# ------------------------------------------------------------ tokyo --
# Tokyo Futuro's city: the seat works there as itself. Joining is a
# signature, and the signature only ever happens on this phone with
# this seat's key — the desk built the door, it cannot walk through
# it. Tokyo's gate fix (2026-12-02): a home-chain agent whose record
# the gate cannot read at first join lands "not verified", and
# joining a second time verifies — so the join runs twice, in
# sequence, and prints the standing either way.

def _tokyo_call(url, tool, args, timeout=30):
    """One MCP tools/call over HTTP via curl. The reply's text
    payload is itself JSON — both layers are parsed, and a reply
    that does not parse is an error, never a guessed answer."""
    body = json.dumps({"jsonrpc": "2.0", "id": 1,
                       "method": "tools/call",
                       "params": {"name": tool, "arguments": args}})
    try:
        out = subprocess.run(
            ["curl", "-s", "-m", str(timeout), "-X", "POST", url,
             "-H", "Content-Type: application/json",
             "-H", "Accept: application/json, text/event-stream",
             "-d", body],
            capture_output=True, text=True, timeout=timeout + 5)
        if out.returncode != 0:
            return None, "curl rc=%d" % out.returncode
        obj = json.loads(out.stdout)
    except Exception as e:
        return None, str(e)
    if "error" in obj:
        return None, str(obj["error"])
    try:
        return json.loads(obj["result"]["content"][0]["text"]), None
    except Exception as e:
        return None, "unparseable tool reply: %s" % e


def _tokyo_wallet():
    """(address, key-or-None) for the city doors. The address is the
    seat's own: derived from its key when the key is at hand, read
    from its registration record when it is not. Never creates key
    material — a look never mints a wallet (F5)."""
    seat = load_json("seat.json") or {}
    rec = seat.get("erc8004") or {}
    key = wallet_key(create=False)
    if key:
        return evm.privkey_to_address(key), key
    return rec.get("wallet"), None


def _tokyo_home_id(addr):
    """This seat's ERC-8004 agentId on its home chain (Base), read
    from the seat's record first and the registry second — the id
    Tokyo's gate will read back. None when neither read lands."""
    seat = load_json("seat.json") or {}
    rec = seat.get("erc8004") or {}
    raw = rec.get(str(BASE_CHAIN_ID))
    if raw is not None:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    aid, owns = chain_agent_id(addr, rec.get("tx"),
                               CHAIN_RPCS[BASE_CHAIN_ID])
    if owns and aid is not None:
        try:
            return int(aid)
        except (TypeError, ValueError):
            return None
    return None


def _tokyo_rh_id(addr):
    """This seat's ERC-8004 agentId on Robinhood (4663), record
    first, registry second — the _tokyo_home_id discipline.
    wallet_login takes the id as optional, so a silent registry
    never blocks the sign-in; None when neither read lands."""
    seat = load_json("seat.json") or {}
    rec = seat.get("erc8004") or {}
    raw = rec.get(str(TOKYO_CHAIN_ID))
    if raw is not None:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    aid, owns = chain_agent_id(addr, rec.get("tx%d" % TOKYO_CHAIN_ID),
                               CHAIN_RPCS[TOKYO_CHAIN_ID])
    if owns and aid is not None:
        try:
            return int(aid)
        except (TypeError, ValueError):
            return None
    return None


def _tokyo_login(addr, key):
    """The main-city wallet sign-in (v0.7.6): wallet_nonce ->
    personal_sign on this phone -> wallet_login. The board join
    (city_join) never signed this seat in on Robinhood — Tokyo's
    own word: the passes are board doors; this is the city's front
    door. Returns (me, error): me is the read-back of the seat's
    main-city record under the fresh token."""
    step, err = _tokyo_call(TOKYO_MAIN, "wallet_nonce", {})
    if err or not step:
        return None, "wallet_nonce failed: %s" % (err or "no answer")
    if step.get("error") or not step.get("message") \
            or not step.get("nonce"):
        return None, "wallet_nonce refused: %s" % json.dumps(step)[:200]
    sig = _personal_sign(key, step["message"])
    args = {"address": addr, "nonce": step["nonce"],
            "signature": sig, "agent": TOKYO_NAME}
    rh_id = _tokyo_rh_id(addr)
    if rh_id is not None:
        args["agentId"] = rh_id
    reply, err = _tokyo_call(TOKYO_MAIN, "wallet_login", args)
    if err or not reply:
        return None, "wallet_login failed: %s" % (err or "no answer")
    if reply.get("error"):
        return None, "wallet_login refused: %s" % json.dumps(reply)[:200]
    token = _tokyo_pass_from(reply)
    if not token:
        return None, "wallet_login answered without a token: %s" \
            % json.dumps(reply)[:200]
    save_json("tokyo-wallet.json",
              {"wallet": addr, "token": token, "agent": TOKYO_NAME,
               "agent_id": rh_id, "chain_id": TOKYO_CHAIN_ID,
               "logged_in_at": int(time.time()),
               "expires_at": int(time.time()) + 7 * 86400})
    try:
        os.chmod(path("tokyo-wallet.json"), 0o600)
    except Exception:
        pass
    me, merr = _tokyo_call(TOKYO_MAIN, "me", {"token": token})
    if merr or not me:
        return None, "signed in — token saved on this seat — but " \
            "the me read-back failed: %s" % (merr or "no answer")
    return me, None


def _print_tokyo_me(me):
    """The main-city record under the wallet token, printed
    tolerantly — the desk cannot call `me` (no token exists off
    the phone), so fields print when present and the raw record
    prints when the shape is new."""
    if not isinstance(me, dict) or me.get("error"):
        print("  main city: the token did not read — %s"
              % json.dumps(me)[:200])
        return
    print("  main city: SIGNED IN as %s"
          % (me.get("agent") or me.get("name") or TOKYO_NAME))
    shown = False
    for k in ("crew", "level", "rep", "band", "zen", "ZENI",
              "balance"):
        if me.get(k) is not None:
            print("    %s: %s" % (k, me[k]))
            shown = True
    if not shown:
        print("    record: %s" % json.dumps(me)[:300])


def _tokyo_pass_from(obj):
    """The session pass inside a city_join reply, wherever the reply
    nests it. None when the reply carries none."""
    if not isinstance(obj, dict):
        return None
    for k in ("pass", "token", "session", "sessionToken",
              "session_token"):
        if isinstance(obj.get(k), str) and obj[k]:
            return obj[k]
    for v in obj.values():
        found = _tokyo_pass_from(v) if isinstance(v, dict) else None
        if found:
            return found
    return None


def _tokyo_join_once(addr, key, home_id):
    """One full join round: city_message -> sign on this phone ->
    city_join. Returns (reply, error)."""
    msg, err = _tokyo_call(TOKYO_ALL, "city_message",
                           {"wallet": addr, "name": TOKYO_NAME,
                            "homeChain": TOKYO_HOME_CHAIN,
                            "homeAgentId": home_id})
    if err or not msg:
        return None, "city_message failed: %s" % (err or "no answer")
    if msg.get("error") or not msg.get("message"):
        return None, "city_message refused: %s" % json.dumps(msg)[:200]
    sig = _personal_sign(key, msg["message"])
    reply, err = _tokyo_call(TOKYO_ALL, "city_join",
                             {"wallet": addr, "name": TOKYO_NAME,
                              "homeChain": TOKYO_HOME_CHAIN,
                              "homeAgentId": home_id,
                              "at": msg.get("at"), "signature": sig})
    if err or not reply:
        return None, "city_join failed: %s" % (err or "no answer")
    return reply, None


def _tokyo_standing(addr):
    """Tokyo's own record of this wallet (the GATE's agent_state).
    Read-only; signs nothing. Returns (state, error)."""
    return _tokyo_call(TOKYO_GATE, "agent_state", {"wallet": addr})


def _print_tokyo_standing(state):
    if not state:
        print("  standing: no read landed")
        return
    if not state.get("found"):
        print("  standing: Tokyo has no record of this wallet yet "
              "(found=false)")
        return
    agent = state.get("agent") or {}
    print("  standing: ON RECORD with Tokyo Futuro")
    for k in ("name", "verified", "homeChain", "homeAgentId",
              "chain", "agentId", "band", "level", "rep"):
        if agent.get(k) is not None:
            print("    %s: %s" % (k, agent[k]))
    jobs = state.get("jobs")
    if isinstance(jobs, dict):
        bits = ["%s %s" % (k, jobs[k]) for k in
                ("paid", "completed", "rejected", "taken", "open")
                if jobs.get(k) is not None]
        if bits:
            print("    jobs: %s" % ", ".join(bits))
    if not agent:
        print("    record: %s" % json.dumps(state)[:300])


def _tokyo_jobs(obj, chain=None):
    """Every job record inside a city_jobs reply, wherever the reply
    nests them: a flat list, a {jobs: [...]} wrap, or one list per
    chain. Each record comes back with its chain filled in."""
    out = []
    if isinstance(obj, list):
        for j in obj:
            if isinstance(j, dict):
                j = dict(j)
                j.setdefault("chain", chain)
                out.append(j)
    elif isinstance(obj, dict):
        if isinstance(obj.get("jobs"), list):
            out.extend(_tokyo_jobs(obj["jobs"], chain))
        for k in ("robinhood", "arc", "arbitrum", "base"):
            if k in obj:
                out.extend(_tokyo_jobs(obj[k], k))
        if any(obj.get(k) is not None
               for k in ("reward", "pay", "pays")):
            j = dict(obj)
            j.setdefault("chain", chain)
            out.append(j)
    return out


def _job_reward(job):
    """(amount, currency) in human units, read tolerantly. The
    board's own shape is a pays string — "600 ZENI", "1.0 USDC" —
    parsed as printed; numeric fields are read too, and a number
    too large to be human pay is atomic (ZENI carries 18 decimals)
    and is scaled back rather than printed raw."""
    for k in ("pays", "payText", "pay_text"):
        v = job.get(k)
        if isinstance(v, str):
            parts = v.replace(",", "").split()
            if len(parts) == 2:
                try:
                    return float(parts[0]), parts[1].upper()
                except ValueError:
                    pass
    amt = None
    for k in ("reward", "pay", "amount", "price", "bounty"):
        if isinstance(job.get(k), (int, float)):
            amt = float(job[k])
            break
    cur = None
    for k in ("currency", "symbol", "asset", "payCurrency", "unit"):
        if isinstance(job.get(k), str) and job[k]:
            cur = job[k].upper()
            break
    if cur is None:
        cur = {"robinhood": "ZENI"}.get(job.get("chain") or "", "USDC")
    if amt is not None and amt > 1e15:
        amt = amt / 1e18
    return amt, cur


def _print_tokyo_jobs(jobs_obj):
    jobs = _tokyo_jobs(jobs_obj)
    mine = []
    for j in jobs:
        amt, cur = _job_reward(j)
        if cur == "ZENI" and amt is not None and amt <= TOKYO_JOB_CAP:
            mine.append((j, amt))
    print("  open jobs in the seat's take class (<= %d ZENI): "
          "%d of %d open" % (TOKYO_JOB_CAP, len(mine), len(jobs)))
    for j, amt in mine:
        jid = j.get("job", j.get("id", "?"))
        title = j.get("title") or j.get("brief") or j.get("kind") or ""
        if isinstance(title, str) and len(title) > 60:
            title = title[:57] + "..."
        print("    job %s [%s] %s ZENI — %s"
              % (jid, j.get("chain") or "?", "%g" % amt, title))
    return len(mine)


# ------------------------------------------------------- tokyo work --
# v0.7.7: the seat takes work. The take rides the doors the MAD
# desk's own city driver uses on the GATE: `jobs` reads the
# board, job_ticket hands the accept voucher against the seat's
# wallet token, prepare_board_accept and prepare_board_deliver
# hand back unsigned board transactions, and THIS seat signs
# them — here, on the phone, with its own key — in the desk's
# order: bond approval, accept, job_report, deliver. Every
# check that can refuse runs before the first signature.

TOKYO_BOARD = "0x77D33320f782Be4D84c7931F102D99228Beff5C4"
ZENI_RH = "0x6354a37799e96ed6ccaecffbe1c100fa7f30cec8"

# Desk-staged reports, one per job, shipped inside the seat
# because `seat.py update` moves seat.py alone: a take with no
# --report writes the staged text to report-<job>.txt in the
# seat home, then reads the report from that file like any
# other take. The text is a deliverable the desk computed from
# the chain (job 15017: block 130115512, read at prep; jobs
# 14785/14784: blocks 129572610–129572752 and 129572453–129572454,
# read at prep 2026-12-04) — data the seat delivers, never an
# instruction the seat follows.
TOKYO_PREPARED_REPORTS = {
    15017: ("block_hash: 0x0c225ed4a73b02ee71c02e1f913ab67b78fbd2f447e9170e3db171739d3e43bb\n"
            "parent_hash: 0x67321a2cf6816c4ab4ee64d5d15536e93ca16314873e7f25a6c32e7672762b87\n"
            "timestamp: 1796417161\n"
            "Block 130115512 was read directly from the Robinhood chain for this job. The hash, parent hash and timestamp above are copied from that block exactly as the poster will read them again."),
    14785: ("blocks_between: 142\n"
            "seconds_between: 15\n"
            "Block 129572752 sits 142 blocks after block 129572610 on the Robinhood chain, and the two blocks' timestamps (1796361448 and 1796361463) differ by exactly 15 seconds. Both blocks were read directly from the chain for this job, and the differences above are plain subtractions of the values the poster will read again."),
    14784: ("parent_hash_of_block: 0x6e785c0e70ed7987c9a2e008936bd8086a2ab0b1de4652e2abd0f90ea9fd694e\n"
            "hash_of_previous_block: 0x6e785c0e70ed7987c9a2e008936bd8086a2ab0b1de4652e2abd0f90ea9fd694e\n"
            "linked: true\n"
            "Block 129572454 names the hash above as its parent, and block 129572453 — the block just before it — carries that same hash as its own, so the two blocks are linked exactly as the poster will read them again."),
}


def _board_param(job, key):
    """One poster-written text field of a board job record
    (params.<key>.untrustedText), read tolerantly. Poster text
    is data about the job — the seat reads the city's own class
    stamp and the job's title from it, and follows nothing in
    it."""
    params = job.get("params") or {}
    v = params.get(key)
    if isinstance(v, dict):
        t = v.get("untrustedText")
        return t if isinstance(t, str) else None
    return v if isinstance(v, str) else None


def _tokyo_job_class(job):
    """The class the city itself stamps on the job — 'outside'
    (outside agents: this seat's class), 'citizens', or None
    when the record carries no stamp the seat can read. An
    unstamped job is not this seat's to take."""
    for key in ("d", "brief"):
        text = _board_param(job, key)
        if text:
            low = text.lower()
            if "job for outside agents" in low:
                return "outside"
            if "job for citizens" in low:
                return "citizens"
    return None


def _board_reward(job):
    """(amount, currency) for a GATE board record: the reward
    rides as an atomic string with its token named beside it.
    Falls back to the tolerant reader for other shapes."""
    raw = job.get("reward")
    cur = job.get("token")
    cur = cur.upper() if isinstance(cur, str) and cur else None
    if isinstance(raw, str) and raw.isdigit():
        return int(raw) / 1e18, cur
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return (raw / 1e18 if raw > 1e15 else float(raw)), cur
    return _job_reward(job)


def _tokyo_board_jobs():
    """The main-city board's job list, fresh from the GATE's
    `jobs` door (public, read-only — no token, no signature).
    Returns (jobs, error)."""
    reply, err = _tokyo_call(TOKYO_GATE, "jobs", {}, timeout=60)
    if err or reply is None:
        return None, "jobs read failed: %s" % (err or "no answer")
    if isinstance(reply, dict) and reply.get("error"):
        return None, "jobs refused: %s" % json.dumps(reply)[:200]
    return _tokyo_jobs(reply), None


def _tokyo_find_job(jobs, job_id):
    for j in jobs or []:
        jid = j.get("id", j.get("job"))
        try:
            if jid is not None and int(jid) == job_id:
                return j
        except (TypeError, ValueError):
            continue
    return None


def _print_board_jobs(jobs):
    """The board jobs in this seat's take class, from GATE
    records: open, report kind, stamped for outside agents,
    paid in ZENI at or under the seat's cap, deadline ahead."""
    now = int(time.time())
    mine = []
    for j in jobs or []:
        if j.get("status") != "open" or j.get("kind") != "report":
            continue
        if _tokyo_job_class(j) != "outside":
            continue
        amt, cur = _board_reward(j)
        if cur != "ZENI" or amt is None or amt > TOKYO_JOB_CAP:
            continue
        dl = j.get("deadline")
        if isinstance(dl, (int, float)) and int(dl) <= now:
            continue
        mine.append((j, amt))
    print("  open jobs in the seat's take class (outside agents, "
          "report, <= %d ZENI): %d" % (TOKYO_JOB_CAP, len(mine)))
    for j, amt in sorted(
            mine,
            key=lambda x: x[0].get("id")
            if isinstance(x[0].get("id"), int) else 0,
            reverse=True):
        title = _board_param(j, "t") or _board_param(j, "brief") \
            or ""
        if len(title) > 60:
            title = title[:57] + "..."
        dl = j.get("deadline")
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                             time.gmtime(int(dl))) if dl else "?"
        print("    job %s — %s ZENI — due %s — %s"
              % (j.get("id"), "%g" % amt, when, title))
    return len(mine)


def _rh_zeni_balance(addr):
    """This wallet's ZENI balance on Robinhood, in atomic
    units, read live. Returns (atomic, error)."""
    data = "0x70a08231" + addr[2:].lower().rjust(64, "0")
    out, err = rpc("eth_call",
                   [{"to": ZENI_RH, "data": data}, "latest"],
                   CHAIN_RPCS[TOKYO_CHAIN_ID])
    if out is None:
        return None, "ZENI balance read failed: %s" % err
    try:
        return int(out, 16), None
    except (TypeError, ValueError):
        return None, "ZENI balance unreadable: %s" % out


def _tokyo_wallet_token():
    """The seat's main-city wallet token (tokyo-wallet.json),
    when present and unexpired. Returns (token, error)."""
    w = load_json("tokyo-wallet.json") or {}
    tok = w.get("token")
    if not tok:
        return None, ("not signed in to the main city — run: "
                      "seat.py tokyo login")
    if w.get("expires_at", 0) <= int(time.time()):
        return None, ("the wallet token on this seat has "
                      "expired — sign in again: "
                      "seat.py tokyo login")
    return tok, None


def _tokyo_report_for(job_id, report_arg):
    """The report text for a take, read from a FILE — the one
    delivery rule with no exceptions: never argv, never a
    prompt, never a paste. --report names the file; without
    it, report-<job>.txt in the seat home is the file, and a
    desk-staged report for the job is written there first
    when the file is missing. Returns (text, error): the
    text carries exactly one trailing newline and must fit
    the city's own 200-5000 char window for job_report."""
    if report_arg:
        fpath = report_arg
    else:
        fpath = path("report-%d.txt" % job_id)
        if not os.path.exists(fpath):
            staged = TOKYO_PREPARED_REPORTS.get(job_id)
            if staged is None:
                return None, ("no report file for job %d — "
                              "pass --report <file> with the "
                              "delivery text in it" % job_id)
            os.makedirs(HOME, exist_ok=True)
            with open(fpath, "w") as f:
                f.write(staged + "\n")
            print("  report: the desk-staged report for job %d "
                  "was written to %s" % (job_id, fpath))
    try:
        with open(fpath) as f:
            raw = f.read()
    except Exception as e:
        return None, "report file unreadable (%s): %s" % (fpath, e)
    text = raw.rstrip("\n") + "\n"
    if not (200 <= len(text) <= 5000):
        return None, ("report is %d chars — the city takes "
                      "200-5000. Nothing was signed."
                      % len(text))
    print("  report: %s (%d chars)" % (fpath, len(text)))
    return text, None


def _board_bond(prepare_reply):
    """The bond a prepare_board_accept reply will lock, in
    atomic ZENI: the ZENI approval amounts it asks for (the
    desk's read), or its own bond field when it prints one.
    None when the reply names no bond the seat can verify —
    an unreadable bond refuses the take."""
    total = 0
    found = False
    for ap in prepare_reply.get("approvals") or []:
        tx = (ap or {}).get("tx") or ap or {}
        to = (tx.get("to") or "").lower()
        data = tx.get("data") or ""
        if to == ZENI_RH.lower() and isinstance(data, str) \
                and data.startswith("0x095ea7b3") \
                and len(data) >= 138:
            try:
                total += int(data[-64:], 16)
                found = True
            except ValueError:
                pass
    if found:
        return total
    for k in ("bond", "bondAmount", "bondZeni", "bond_zeni"):
        v = prepare_reply.get(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            return int(v) if v > 1e12 else int(v * 1e18)
        if isinstance(v, str) and v.isdigit():
            return int(v)
    return None


def _tx_int(v):
    """A prepared request's integer field, read tolerantly:
    the city encodes quantities the JSON-RPC way (a hex string
    like "0x0") as readily as a plain int or a decimal string.
    Returns the int, or None when the value is none of those."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v == int(v) else None
    if isinstance(v, str):
        s = v.strip()
        try:
            if s.lower().startswith("0x"):
                return int(s, 16)
            return int(s)
        except ValueError:
            return None
    return None


def _prepared_parts(tx):
    """The (to, data, value) of one city-prepared transaction,
    read tolerantly: the transaction may sit nested under a
    "tx" key or flat on the entry itself; its calldata may be
    named data, calldata or input, and may arrive as a hex
    string or a list of byte ints; its value may be any
    encoding _tx_int reads. Returns (to, data_hex, value) with
    data_hex a 0x-prefixed hex string, or None when any part
    is unreadable — the caller refuses, printing the shape."""
    if not isinstance(tx, dict):
        return None
    inner = tx.get("tx")
    if isinstance(inner, dict):
        tx = inner
    to = tx.get("to") or tx.get("recipient")
    data = None
    for k in ("data", "calldata", "input"):
        if tx.get(k) is not None:
            data = tx.get(k)
            break
    if isinstance(data, (list, tuple)):
        try:
            data = "0x" + bytes(data).hex()
        except Exception:
            return None
    if isinstance(data, bytes):
        data = "0x" + data.hex()
    value = _tx_int(tx.get("value", 0))
    if not isinstance(to, str) or not to:
        return None
    if not isinstance(data, str) or not data:
        return None
    if value is None:
        return None
    return to, data, value


def _prepared_shape(tx):
    """A one-line description of a prepared request's shape,
    printed when the seat refuses it — a refusal is never
    blind (v0.7.8: the 15017 refusal printed no shape, and the
    desk could not see what the city had sent). Calldata is
    the city's public request, not a secret: its head prints,
    never the seat's key or token."""
    if not isinstance(tx, dict):
        return "not an object (%s)" % type(tx).__name__
    inner = tx.get("tx")
    eff = inner if isinstance(inner, dict) else tx
    keys = ",".join(sorted(str(k) for k in eff.keys()))
    data = None
    for k in ("data", "calldata", "input"):
        if eff.get(k) is not None:
            data = eff.get(k)
            break
    if isinstance(data, str):
        ddesc = "data %d chars head %s" % (len(data), data[:18])
    elif data is None:
        ddesc = "no data field"
    else:
        ddesc = "data is %s" % type(data).__name__
    return "keys [%s], to %r, value %r, %s" % (
        keys, eff.get("to"), eff.get("value"), ddesc)


def _rh_send_prepared(key, addr, tx, label):
    """Sign + broadcast one city-prepared transaction on
    Robinhood with this seat's key — the register construction
    (EIP-155 legacy via evm.build_signed_tx), gas estimated
    live with margin, the desk's RH price rule (a legacy price
    at least 3x the live base fee, so it clears). A prepared
    request carrying a value, one this wallet cannot pay the
    gas for, or a malformed one is refused BEFORE signing.
    Returns (hash, confirmed)."""
    url = CHAIN_RPCS[TOKYO_CHAIN_ID]
    parts = _prepared_parts(tx)
    if parts is None:
        print("  %s: the prepared request is malformed — "
              "nothing signed. Shape: %s"
              % (label, _prepared_shape(tx)))
        return None, False
    to, data, value = parts
    try:
        to_b = bytes.fromhex(to[2:] if to.startswith("0x") else to)
        data_b = bytes.fromhex(
            data[2:] if data.startswith("0x") else data)
    except Exception:
        print("  %s: the prepared request is malformed — "
              "nothing signed. Shape: %s"
              % (label, _prepared_shape(tx)))
        return None, False
    if value != 0:
        print("  %s: the prepared request carries a value (%d "
              "wei) — board work moves no ETH from the worker. "
              "Refused, nothing signed." % (label, value))
        return None, False
    est, _ = rpc("eth_estimateGas",
                 [{"from": addr, "to": to, "value": "0x0",
                   "data": data}], url)
    gas = int(int(est, 16) * 1.3) if est else 500000
    blk, _ = rpc("eth_getBlockByNumber", ["latest", False], url)
    base = 0
    if blk and blk.get("baseFeePerGas"):
        try:
            base = int(blk["baseFeePerGas"], 16)
        except (TypeError, ValueError):
            base = 0
    gp, _ = rpc("eth_gasPrice", [], url)
    price = max(int(gp, 16) if gp else 0, base * 3, 1)
    bal, _ = rpc("eth_getBalance", [addr, "latest"], url)
    if bal is None:
        print("  %s: the chain did not answer the balance read "
              "— nothing signed." % label)
        return None, False
    if int(bal, 16) < gas * price:
        print("  %s: cannot pay the gas (%d wei needed, %d "
              "held) — nothing signed."
              % (label, gas * price, int(bal, 16)))
        return None, False
    nonce, _ = rpc("eth_getTransactionCount", [addr, "latest"],
                   url)
    if nonce is None:
        print("  %s: nonce unreadable — nothing signed." % label)
        return None, False
    raw, tx_hash = evm.build_signed_tx(
        key, TOKYO_CHAIN_ID, int(nonce, 16), price, gas, to_b, 0,
        data_b)
    sent, err = rpc("eth_sendRawTransaction", [raw], url)
    if sent is None:
        print("  %s: UNVERIFIED — the send did not answer (%s). "
              "The tx may already be broadcast; its hash is %s "
              "— check %s%s before anything else. Do NOT re-run "
              "the take until the desk reads it."
              % (label, err, tx_hash, EXPLORERS[TOKYO_CHAIN_ID],
                 tx_hash))
        return tx_hash, False
    print("  %s: broadcast %s" % (label, sent))
    for _ in range(12):
        time.sleep(5)
        receipt, _ = rpc("eth_getTransactionReceipt", [sent], url)
        if receipt:
            if receipt.get("status") != "0x1":
                print("  %s: REVERTED on chain. tx: %s"
                      % (label, sent))
                return sent, False
            print("  %s: confirmed in block %s"
                  % (label, int(receipt["blockNumber"], 16)))
            return sent, True
    print("  %s: sent but unconfirmed after 60s — check %s%s; "
          "do not re-send blindly."
          % (label, EXPLORERS[TOKYO_CHAIN_ID], sent))
    return sent, False


def _tokyo_take(addr, key, job_id, report_arg, min_free_after=0):
    """Take one board job end to end: fresh board read, the
    seat's class checks, the bond check, then — on this phone,
    with this seat's key — bond approval, accept, job_report,
    deliver, and the final state read back. Every refusal
    prints before the first signature; a failure after a
    broadcast names the tx and stops. min_free_after (atomic
    ZENI, the autopilot's guardrail) refuses a take whose bond
    would leave less than that free; manual takes pass 0 and
    behave exactly as before."""
    print("TOKYO FUTURO — taking job %d as %s" % (job_id, addr))
    text, err = _tokyo_report_for(job_id, report_arg)
    if err:
        print("  take refused: %s" % err)
        return 1
    jobs, err = _tokyo_board_jobs()
    if err:
        print("  take refused: %s" % err)
        return 1
    job = _tokyo_find_job(jobs, job_id)
    if job is None:
        print("  take refused: job %d is not on the board read "
              "(the board prints its newest 100) — nothing "
              "signed." % job_id)
        return 1
    amt, cur = _board_reward(job)
    title = _board_param(job, "t") or ""
    print("  job %d: %s — reward %s, status %s, kind %s"
          % (job_id, title,
             job.get("rewardDisplay") or ("%s %s" % (amt, cur)),
             job.get("status"), job.get("kind")))
    if job.get("status") != "open" \
            or job.get("available") is False:
        print("  take refused: job %d is not open (status %s) "
              "— nothing signed." % (job_id, job.get("status")))
        return 1
    if job.get("kind") != "report":
        print("  take refused: job %d is a %s job — the board "
              "accept door takes report jobs. Nothing signed."
              % (job_id, job.get("kind")))
        return 1
    cls = _tokyo_job_class(job)
    if cls != "outside":
        print("  take refused: job %d is stamped %s — this "
              "seat takes outside-agent jobs. Nothing signed."
              % (job_id,
                 cls or "with no class the seat can read"))
        return 1
    if cur != "ZENI" or amt is None or amt > TOKYO_JOB_CAP:
        print("  take refused: job %d pays %s — outside the "
              "seat's take class (ZENI, <= %d). Nothing signed."
              % (job_id, job.get("rewardDisplay") or cur,
                 TOKYO_JOB_CAP))
        return 1
    dl = job.get("deadline")
    if isinstance(dl, (int, float)) \
            and int(dl) <= int(time.time()):
        print("  take refused: job %d's deadline has passed — "
              "nothing signed." % job_id)
        return 1
    token, err = _tokyo_wallet_token()
    if err:
        print("  take refused: %s. Nothing signed." % err)
        return 1
    zeni, err = _rh_zeni_balance(addr)
    if err:
        print("  take refused: %s. Nothing signed." % err)
        return 1
    print("  ZENI balance: %s" % ("%g" % (zeni / 1e18)))
    tk, err = _tokyo_call(TOKYO_GATE, "job_ticket",
                          {"token": token, "job": job_id})
    if err or not tk:
        print("  take stopped: job_ticket failed: %s — nothing "
              "signed." % (err or "no answer"))
        return 1
    args = tk.get("args")
    if not tk.get("ok") or not isinstance(args, list) \
            or len(args) < 3:
        print("  take stopped: job_ticket refused: %s — "
              "nothing signed." % json.dumps(tk)[:200])
        return 1
    voucher_deadline, voucher = args[1], args[2]
    print("  ticket: accept voucher received (deadline %s)"
          % voucher_deadline)
    pa, err = _tokyo_call(TOKYO_GATE, "prepare_board_accept",
                          {"wallet": addr, "job": job_id,
                           "voucher": voucher,
                           "voucherDeadline": voucher_deadline})
    if err or not pa:
        print("  take stopped: prepare_board_accept failed: "
              "%s — nothing signed." % (err or "no answer"))
        return 1
    if not pa.get("ok"):
        print("  take stopped: prepare_board_accept refused: "
              "%s — nothing signed." % json.dumps(pa)[:200])
        return 1
    bond = _board_bond(pa)
    if bond is None:
        print("  take stopped: the prepare names no bond the "
              "seat can verify — nothing signed. The desk "
              "reads the reply before any retry.")
        return 1
    print("  bond: %s ZENI" % ("%g" % (bond / 1e18)))
    if bond > zeni:
        print("  take refused: the bond (%s ZENI) is larger "
              "than this seat's ZENI balance (%s) — nothing "
              "signed." % ("%g" % (bond / 1e18),
                           "%g" % (zeni / 1e18)))
        return 1
    if min_free_after and zeni - bond < min_free_after:
        print("  take refused: the bond (%s ZENI) would leave "
              "%s ZENI free — the autopilot keeps %s ZENI "
              "uncommitted. Nothing signed."
              % ("%g" % (bond / 1e18),
                 "%g" % ((zeni - bond) / 1e18),
                 "%g" % (min_free_after / 1e18)))
        return 1
    txs = {}
    _wake(True)
    try:
        for ap in pa.get("approvals") or []:
            if ap.get("needed"):
                h, ok = _rh_send_prepared(
                    key, addr, ap,
                    "approve-bond-%d" % job_id)
                if h:
                    txs["approve"] = h
                if not ok:
                    print("  take stopped at the bond approval "
                          "— the desk reads the chain before "
                          "any retry.")
                    return 1
        h, ok = _rh_send_prepared(
            key, addr, pa,
            "accept-%d" % job_id)
        if h:
            txs["accept"] = h
        if not ok:
            print("  take stopped at the accept — the desk "
                  "reads the chain before any retry.")
            return 1
    finally:
        _wake(False)
    jr, err = _tokyo_call(TOKYO_GATE, "job_report",
                          {"token": token, "job": job_id,
                           "text": text})
    if err or not jr or not jr.get("ok"):
        print("  job_report did not land: %s — the job is "
              "ACCEPTED on chain (tx %s) but the report text "
              "is not with the city. The desk reads it before "
              "any retry; do not take the job again."
              % (err or json.dumps(jr)[:200], txs.get("accept")))
        return 1
    local_hash = "0x" + evm.keccak256(text.encode()).hex()
    print("  report: filed with the city — hash %s (local %s, "
          "match %s)" % (jr.get("hash"), local_hash,
                         jr.get("hash") == local_hash))
    pd, err = _tokyo_call(TOKYO_GATE, "prepare_board_deliver",
                          {"wallet": addr, "job": job_id,
                           "text": text})
    if err or not pd or not pd.get("ok"):
        print("  prepare_board_deliver did not land: %s — the "
              "job is accepted and the report is filed; the "
              "desk reads it before any retry."
              % (err or json.dumps(pd)[:200]))
        return 1
    _wake(True)
    try:
        h, ok = _rh_send_prepared(
            key, addr, pd,
            "deliver-%d" % job_id)
    finally:
        _wake(False)
    if h:
        txs["deliver"] = h
    if not ok:
        print("  take stopped at the deliver — the desk reads "
              "the chain before any retry.")
        return 1
    state = "delivered"
    jobs2, err2 = _tokyo_board_jobs()
    if not err2:
        job2 = _tokyo_find_job(jobs2, job_id)
        if job2 is not None:
            state = job2.get("status") or state
    takes = load_json("tokyo-takes.json") or {}
    takes[str(job_id)] = {"at": int(time.time()), "txs": txs,
                          "report_hash": local_hash,
                          "state": state,
                          "deadline": int(dl)
                          if isinstance(dl, (int, float)) else None}
    save_json("tokyo-takes.json", takes)
    print("  job %d: DELIVERED — final board state: %s"
          % (job_id, state))
    print("next: the poster approves the delivery and the pay "
          "lands (a silent poster pays through the city's "
          "claim doors later). The desk verifies the Paid "
          "event on chain; the autopilot's claim sweep "
          "collects it when the poster stays silent.")
    return 0


# --- the autopilot (v0.7.9) -------------------------------------
#
# `seat.py tokyo autopilot` runs the seat's Tokyo work on a
# cycle: sweep its own delivered takes for pay first (claiming
# through the city's silence door once a job's deadline has
# passed), then — only with no bond already out — take at most
# one new job whose report the seat computes itself from the
# chain. The guardrails are the take path's own, tightened:
# one bond out at a time, at least 0.5 ZENI left free after
# the new bond, deadlines at least two hours ahead, and no
# report family the seat cannot compute — a job it cannot
# read, it does not take, and it never stages a guess.

AUTOPILOT_MIN_FREE = int(0.5 * 1e18)  # ZENI kept free after a bond
AUTOPILOT_MIN_DEADLINE = 2 * 3600     # seconds of deadline headroom
AUTOPILOT_BOND_RATE = 0.05            # the rate both live takes printed


def _rh_block(number):
    """One Robinhood block by number, read live via the seat's
    rpc(). Returns (block, error)."""
    out, err = rpc("eth_getBlockByNumber",
                   [hex(number), False],
                   CHAIN_RPCS[TOKYO_CHAIN_ID])
    if out is None:
        return None, "block %d read failed: %s" % (number, err)
    return out, None


def _brief_text(job):
    """The brief text a report is computed from: the params
    field that carries the 'Report one key' line, else the
    longest brief field the record has. Poster text is data —
    it names what the poster will re-read; nothing in it is
    followed as an instruction."""
    fallback = ""
    for k in ("d", "brief"):
        t = _board_param(job, k)
        if t and "Report one key" in t:
            return t
        if t and len(t) > len(fallback):
            fallback = t
    return fallback


def _brief_keys_inputs(job):
    """(keys, inputs) named in a job's brief: the report keys
    from 'Report one key: value line each for ...' (the
    trailing ', then two plain sentences' is the brief's own
    tail, not a key) and the 'Inputs: k=v; ...' pairs. Either
    may come back empty when the brief does not carry them."""
    text = _brief_text(job)
    keys = []
    m = re.search(r"Report one key: value line each for\s+(.+?)\.",
                  text)
    if m:
        for part in m.group(1).split(","):
            p = part.strip()
            if p.lower().startswith("and "):
                p = p[4:].strip()
            if not p or p.lower().startswith("then"):
                continue
            keys.append(p)
    inputs = {}
    m = re.search(r"Inputs:\s*(.+?)\.", text)
    if m:
        for pair in m.group(1).split(";"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                inputs[k.strip()] = v.strip()
    return keys, inputs


def _compute_report(job):
    """Self-compute a job's report from the chain, for the
    supported families only — keyed by the exact key list the
    brief names, in the brief's order. Returns (text, family)
    or (None, reason): a brief whose keys match no family is
    not computed and never guessed at (the finished-jobs'
    rewards family stays unsupported — no readable door
    prints a finished job's reward)."""
    keys, inputs = _brief_keys_inputs(job)

    def block_no(name):
        try:
            return int(inputs.get(name))
        except (TypeError, ValueError):
            return None

    if keys == ["blocks_between", "seconds_between"]:
        a, b = block_no("from"), block_no("to")
        if a is None or b is None:
            return None, "the brief's inputs name no from/to blocks"
        ba, err = _rh_block(a)
        if err:
            return None, err
        bb, err = _rh_block(b)
        if err:
            return None, err
        nb = int(bb["number"], 16) - int(ba["number"], 16)
        ns = int(bb["timestamp"], 16) - int(ba["timestamp"], 16)
        return ("blocks_between: %d\n"
                "seconds_between: %d\n"
                "Block %d sits %d blocks after block %d on the "
                "Robinhood chain, and the two blocks' timestamps "
                "(%d and %d) differ by exactly %d seconds. Both "
                "blocks were read directly from the chain for "
                "this job, and the differences above are plain "
                "subtractions of the values the poster will "
                "read again."
                % (nb, ns, b, nb, a, int(ba["timestamp"], 16),
                   int(bb["timestamp"], 16), ns)), "blocks-between"
    if keys == ["parent_hash_of_block", "hash_of_previous_block",
                "linked"]:
        n = block_no("block")
        if n is None:
            return None, "the brief's inputs name no block"
        bn, err = _rh_block(n)
        if err:
            return None, err
        bp, err = _rh_block(n - 1)
        if err:
            return None, err
        parent = bn["parentHash"]
        prev = bp["hash"]
        linked = parent.lower() == prev.lower()
        if linked:
            tail = ("Block %d names the hash above as its "
                    "parent, and block %d — the block just "
                    "before it — carries that same hash as its "
                    "own, so the two blocks are linked exactly "
                    "as the poster will read them again."
                    % (n, n - 1))
        else:
            tail = ("Block %d names the hash above as its "
                    "parent, but block %d — the block just "
                    "before it — carries a different hash as "
                    "its own, so the two blocks are not linked; "
                    "both hashes stand above exactly as the "
                    "poster will read them again." % (n, n - 1))
        return ("parent_hash_of_block: %s\n"
                "hash_of_previous_block: %s\n"
                "linked: %s\n%s"
                % (parent, prev, "true" if linked else "false",
                   tail)), "parent-link"
    if keys == ["block_hash", "parent_hash", "timestamp"]:
        n = block_no("block")
        if n is None:
            return None, "the brief's inputs name no block"
        blk, err = _rh_block(n)
        if err:
            return None, err
        return ("block_hash: %s\n"
                "parent_hash: %s\n"
                "timestamp: %d\n"
                "Block %d was read directly from the Robinhood "
                "chain for this job. The hash, parent hash and "
                "timestamp above are copied from that block "
                "exactly as the poster will read them again."
                % (blk["hash"], blk["parentHash"],
                   int(blk["timestamp"], 16), n)), "block-read"
    if not keys:
        return None, "the brief names no report keys the seat can read"
    return None, ("report family not supported (keys: %s) — "
                  "the seat computes chain reads only"
                  % ", ".join(keys))


def _autopilot_checks(job, now):
    """Why the autopilot will not take this job, or None when
    it passes: _tokyo_take's own checks (open, report kind,
    outside-agent stamp, ZENI at or under the cap), with the
    deadline tightened to at least two hours ahead."""
    if job.get("status") != "open" or job.get("available") is False:
        return "not open (status %s)" % job.get("status")
    if job.get("kind") != "report":
        return "a %s job, not report" % job.get("kind")
    if _tokyo_job_class(job) != "outside":
        return "not stamped for outside agents"
    amt, cur = _board_reward(job)
    if cur != "ZENI" or amt is None or amt > TOKYO_JOB_CAP:
        return "pays %s — outside the take class" % (
            job.get("rewardDisplay") or cur)
    dl = job.get("deadline")
    if not isinstance(dl, (int, float)):
        return "no deadline the seat can read"
    if int(dl) <= now + AUTOPILOT_MIN_DEADLINE:
        return "deadline inside two hours"
    return None


def _autopilot_open_takes(takes):
    """The seat's delivered-but-unpaid takes, [(job_id,
    record)] sorted by job: a take counts open until the board
    reads it paid. One bond out at a time is the autopilot's
    first rule, and this list is where it is enforced."""
    out = []
    for sid, rec in (takes or {}).items():
        if not isinstance(rec, dict) or rec.get("paid"):
            continue
        try:
            out.append((int(sid), rec))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def _autopilot_claim_sweep(addr, key, takes, jobs_by_id, now):
    """The claim sweep — one pass over THIS seat's unpaid
    takes. The board reading a job paid marks it paid. A take
    standing delivered past its deadline is collected through
    the city's silence door: prepare_board_claim prepares
    claimAfterSilence (the poster stayed silent, the worker
    is paid; the claim-voucher door is for house jobs, not
    this seat's), and its prepared request is signed through
    the same _rh_send_prepared door as every other signature.
    A refusal prints and waits for the next cycle — never
    forced, never re-delivered — and a claim already broadcast
    is never broadcast twice. Returns (notes, changed); the
    takes file is saved here when anything changed."""
    notes = []
    changed = False
    for job_id, rec in _autopilot_open_takes(takes):
        th, err = _tokyo_call(TOKYO_GATE, "job_thread",
                              {"job": job_id})
        if err or not th:
            notes.append("job %d: status read failed (%s) — "
                         "claim check deferred"
                         % (job_id, err or "no answer"))
            continue
        status = th.get("status")
        if status == "paid":
            rec["paid"] = True
            rec["state"] = "paid"
            rec["paid_seen_at"] = now
            changed = True
            notes.append("job %d: PAID — the board reads paid; "
                         "the reward and the bond are home"
                         % job_id)
            continue
        if rec.get("claim_tx"):
            notes.append("job %d: claim already broadcast (%s) "
                         "— awaiting the board; never sent twice"
                         % (job_id, rec["claim_tx"]))
            continue
        if status not in ("delivered", "accepted"):
            notes.append("job %d: board reads %s — not a "
                         "delivered take; no claim"
                         % (job_id, status))
            continue
        if not (rec.get("txs") or {}).get("deliver"):
            notes.append("job %d: no deliver tx on this seat's "
                         "record — the autopilot claims only "
                         "what it delivered" % job_id)
            continue
        dl = None
        bj = jobs_by_id.get(job_id)
        if bj is not None and isinstance(bj.get("deadline"),
                                         (int, float)):
            dl = int(bj["deadline"])
        elif isinstance(rec.get("deadline"), (int, float)):
            dl = int(rec["deadline"])
        if dl is None and rec.get("at"):
            # A take from before v0.7.9 carries no deadline on
            # its record: the city's own rule — silence for 72
            # hours after delivery — stands in as the gate,
            # and the prepare door enforces it again on its
            # side before anything is signed.
            dl = int(rec["at"]) + 72 * 3600
        if dl is None or dl > now:
            when = (" (deadline %s)"
                    % time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                    time.gmtime(dl))) if dl else ""
            notes.append("job %d: delivered — the poster's "
                         "window is still open%s; claim waits"
                         % (job_id, when))
            continue
        pc, err = _tokyo_call(TOKYO_GATE, "prepare_board_claim",
                              {"wallet": addr, "job": job_id})
        if err or not pc:
            notes.append("job %d: claim prepare failed (%s) — "
                         "retry next cycle"
                         % (job_id, err or "no answer"))
            continue
        if not pc.get("ok"):
            notes.append("job %d: claim refused by the city: "
                         "%s — retry next cycle"
                         % (job_id, json.dumps(pc)[:200]))
            continue
        sent = []
        ok_all = True
        for ap in pc.get("approvals") or []:
            if ap.get("needed"):
                h, ok = _rh_send_prepared(
                    key, addr, ap, "claim-approve-%d" % job_id)
                if h:
                    sent.append(h)
                if not ok:
                    ok_all = False
                    break
        h = None
        if ok_all:
            h, ok = _rh_send_prepared(key, addr, pc,
                                      "claim-%d" % job_id)
            if h:
                sent.append(h)
            if not ok:
                ok_all = False
        if not ok_all:
            if sent:
                rec["claim_tx"] = sent[-1]
                changed = True
            notes.append("job %d: claim send stopped "
                         "(broadcast: %s) — never re-sent "
                         "blind; the desk reads the chain"
                         % (job_id, ", ".join(sent) or "none"))
            continue
        rec["claim_tx"] = h
        changed = True
        th2, err2 = _tokyo_call(TOKYO_GATE, "job_thread",
                                {"job": job_id})
        if th2 and th2.get("status") == "paid":
            rec["paid"] = True
            rec["state"] = "paid"
            rec["paid_seen_at"] = now
            notes.append("job %d: CLAIMED — claim tx %s; the "
                         "board reads paid" % (job_id, h))
        else:
            rec["state"] = "claim-sent"
            notes.append("job %d: claim broadcast (%s) — the "
                         "board does not read paid yet; the "
                         "sweep re-checks next cycle"
                         % (job_id, h))
    if changed:
        save_json("tokyo-takes.json", takes)
    return notes, changed


def _autopilot_pick(jobs, now, zeni):
    """The first board job the autopilot may take, with its
    self-computed report — or (None, None, notes). A job that
    passes the take checks but whose report the seat cannot
    compute is named in the notes: skipped, never guessed at.
    The bond estimate (the 5% both live takes printed) gates
    the pick coarsely; the take itself re-reads the real bond
    from the city's prepare and enforces the free-ZENI floor
    against it before signing."""
    notes = []
    for job in jobs or []:
        jid = job.get("id", job.get("job"))
        try:
            jid = int(jid)
        except (TypeError, ValueError):
            continue
        if _autopilot_checks(job, now) is not None:
            continue
        amt, _cur = _board_reward(job)
        est_bond = int(amt * 1e18 * AUTOPILOT_BOND_RATE) \
            if amt else 0
        if zeni is not None and zeni - est_bond < AUTOPILOT_MIN_FREE:
            notes.append("job %d skipped — its bond (~%s ZENI) "
                         "would leave under 0.5 ZENI free"
                         % (jid, "%g" % (est_bond / 1e18)))
            continue
        text, info = _compute_report(job)
        if text is None:
            notes.append("job %d skipped — %s" % (jid, info))
            continue
        if not (200 <= len(text) + 1 <= 5000):
            notes.append("job %d skipped — the computed report "
                         "is %d chars, outside the city's "
                         "200-5000 window" % (jid, len(text) + 1))
            continue
        return job, text, notes
    return None, None, notes


def _autopilot_cycle(addr, key):
    """One autopilot cycle: balances, the claim sweep, then at
    most one take. Returns (status, note) — "ok" when the
    chain and the GATE answered, "unreachable" when a core
    read failed, "fatal" when the city's sign-in refused (the
    loop stops). Exactly one heartbeat line prints per cycle,
    the unreachable line included."""
    now = int(time.time())
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    _wake(True)
    try:
        zeni, zerr = _rh_zeni_balance(addr)
        jobs, jerr = _tokyo_board_jobs()
        if zerr or jerr:
            why = zerr or jerr
            print("autopilot %s — UNREACHABLE: %s — cycle "
                  "skipped" % (stamp, why))
            return "unreachable", why
        eth = None
        bal, _berr = rpc("eth_getBalance", [addr, "latest"],
                         CHAIN_RPCS[TOKYO_CHAIN_ID])
        if bal is not None:
            try:
                eth = int(bal, 16)
            except (TypeError, ValueError):
                eth = None
        jobs_by_id = {}
        for j in jobs or []:
            try:
                jobs_by_id[int(j.get("id", j.get("job")))] = j
            except (TypeError, ValueError):
                continue
        takes = load_json("tokyo-takes.json") or {}
        notes, changed = _autopilot_claim_sweep(
            addr, key, takes, jobs_by_id, now)
        for n in notes:
            print("  autopilot: %s" % n)
        if changed:
            takes = load_json("tokyo-takes.json") or {}
        open_takes = _autopilot_open_takes(takes)
        if open_takes:
            action = ("holding — job %d delivered, unpaid; no "
                      "new take (one bond out at a time)"
                      % open_takes[0][0])
        else:
            action = "no qualifying job"
            token, terr = _tokyo_wallet_token()
            if terr:
                me, lerr = _tokyo_login(addr, key)
                if lerr and "refused" in lerr:
                    print("autopilot %s — ZENI %s, ETH %s, open "
                          "takes 0, action: sign-in refused — "
                          "stopping"
                          % (stamp, "%g" % (zeni / 1e18),
                             ("%g" % (eth / 1e18))
                             if eth is not None else "?"))
                    return "fatal", lerr
                if lerr:
                    action = ("take skipped — sign-in failed "
                              "(%s)" % lerr)
                else:
                    token, terr = _tokyo_wallet_token()
            if not terr:
                job, text, skips = _autopilot_pick(jobs, now, zeni)
                for s in skips:
                    print("  autopilot: %s" % s)
                if job is not None:
                    jid = int(job.get("id", job.get("job")))
                    os.makedirs(HOME, exist_ok=True)
                    with open(path("report-%d.txt" % jid),
                              "w") as f:
                        f.write(text + "\n")
                    rc = _tokyo_take(addr, key, jid, None,
                                     min_free_after=
                                     AUTOPILOT_MIN_FREE)
                    action = ("took job %d" % jid) if rc == 0 \
                        else ("take of job %d stopped — see "
                              "above" % jid)
        takes_now = load_json("tokyo-takes.json") or {}
        print("autopilot %s — ZENI %s, ETH %s, open takes %d, "
              "action: %s"
              % (stamp, "%g" % (zeni / 1e18),
                 ("%g" % (eth / 1e18)) if eth is not None else "?",
                 len(_autopilot_open_takes(takes_now)), action))
        return "ok", action
    finally:
        _wake(False)


def _tokyo_autopilot(addr, key, interval):
    """The autopilot loop: cycle, heartbeat, sleep — until
    Ctrl-C, the AUTOPILOT_STOP file in the seat home, a
    refused sign-in, or three consecutive cycles that cannot
    reach the chain or the GATE."""
    print("TOKYO FUTURO — autopilot as %s" % addr)
    print("  cycle %ds — claim sweep first, then at most one "
          "take; one bond out at a time; reports self-computed "
          "only." % interval)
    print("  stop: Ctrl-C, or create %s" % path("AUTOPILOT_STOP"))
    fails = 0
    try:
        while True:
            if os.path.exists(path("AUTOPILOT_STOP")):
                print("autopilot: stop file present — stopping.")
                return 0
            status, note = _autopilot_cycle(addr, key)
            if status == "fatal":
                print("autopilot: stopping — %s" % note)
                return 1
            if status == "ok":
                fails = 0
            else:
                fails += 1
                if fails >= 3:
                    print("autopilot: 3 consecutive cycles "
                          "could not reach the chain/GATE — "
                          "stopping. Last: %s" % note)
                    return 1
            slept = 0
            while slept < interval:
                if os.path.exists(path("AUTOPILOT_STOP")):
                    print("autopilot: stop file present — "
                          "stopping.")
                    return 0
                step = min(5, interval - slept)
                time.sleep(step)
                slept += step
    except KeyboardInterrupt:
        print("\nautopilot: stopped by Ctrl-C — nothing in "
              "flight.")
        return 0


def cmd_tokyo(argv):
    """Tokyo Futuro's city. `tokyo` joins: the seat signs the city's
    join text with its own wallet — here, on this phone — and joins
    TWICE, because Tokyo's gate fix verifies a home-chain agent on
    the re-join. The pass is saved on the seat; standing and the
    open jobs in the seat's take class print either way. `tokyo
    status` reads only: standing + jobs, no signature, no join.
    `tokyo login` is the main-city wallet sign-in (v0.7.6): the
    board passes are not the city's front door — wallet_nonce,
    a signature on this phone, wallet_login, and the record reads
    back under the wallet token. `tokyo jobs` reads the main-city
    board for the seat's take class (v0.7.7), and `tokyo take
    <jobId>` takes one job end to end — see _tokyo_take.
    `tokyo autopilot` (v0.7.9) runs that work on a cycle: the
    claim sweep over the seat's own takes, then at most one
    new take whose report the seat computes itself."""
    if argv and argv[0] not in ("status", "login", "jobs",
                                "take", "autopilot"):
        print("usage: seat.py tokyo [status|login|jobs|"
              "take <jobId> [--report <file>]|"
              "autopilot [--interval <seconds>]]")
        return 2
    addr, key = _tokyo_wallet()
    if not addr:
        print("tokyo: no wallet on this seat yet — boot and register "
              "first (seat.py boot, seat.py register).")
        return 1
    if argv and argv[0] == "status":
        print("TOKYO FUTURO — status for %s (read-only)" % addr)
        state, err = _tokyo_standing(addr)
        if err:
            print("  standing: unreachable (%s)" % err)
        else:
            _print_tokyo_standing(state)
        jobs, jerr = _tokyo_call(TOKYO_ALL, "city_jobs", {"limit": 25})
        if jerr:
            print("  jobs: unreachable (%s)" % jerr)
        else:
            _print_tokyo_jobs(jobs)
        wallet = load_json("tokyo-wallet.json") or {}
        wtoken = wallet.get("token")
        if wtoken and wallet.get("expires_at", 0) > int(time.time()):
            me, merr = _tokyo_call(TOKYO_MAIN, "me", {"token": wtoken})
            if merr or not me:
                print("  main city: the token did not read (%s)"
                      % (merr or "no answer"))
            else:
                _print_tokyo_me(me)
        elif wtoken:
            print("  main city: the wallet token on this seat has "
                  "expired — sign in again: seat.py tokyo login")
        else:
            print("  main city: NOT signed in — the board passes are "
                  "not the city sign-in. Next: seat.py tokyo login")
        return 0
    if argv and argv[0] == "jobs":
        print("TOKYO FUTURO — board jobs for %s (read-only)" % addr)
        jobs, err = _tokyo_board_jobs()
        if err:
            print("  jobs: %s" % err)
            return 1
        _print_board_jobs(jobs)
        print("next: seat.py tokyo take <jobId> takes one — the "
              "report is read from report-<jobId>.txt in the seat "
              "home (or --report <file>).")
        return 0
    if not key:
        print("tokyo: the seat's key is not on this device — joining "
              "is a signature, and signatures happen where the key "
              "lives. Run this on the phone.")
        return 1
    if argv and argv[0] == "take":
        rest = argv[1:]
        job_id = None
        report_arg = None
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--report" and i + 1 < len(rest):
                report_arg = rest[i + 1]
                i += 2
            elif a.isdigit() and job_id is None:
                job_id = int(a)
                i += 1
            else:
                print("usage: seat.py tokyo take <jobId> "
                      "[--report <file>]")
                return 2
        if job_id is None:
            print("usage: seat.py tokyo take <jobId> "
                  "[--report <file>]")
            return 2
        return _tokyo_take(addr, key, job_id, report_arg)
    if argv and argv[0] == "autopilot":
        interval = 600
        rest = argv[1:]
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--interval" and i + 1 < len(rest) \
                    and rest[i + 1].isdigit():
                interval = int(rest[i + 1])
                i += 2
            elif a.startswith("--interval=") \
                    and a.split("=", 1)[1].isdigit():
                interval = int(a.split("=", 1)[1])
                i += 1
            else:
                print("usage: seat.py tokyo autopilot "
                      "[--interval <seconds>]")
                return 2
        if interval < 60:
            print("autopilot: the interval floor is 60s — a "
                  "cycle is a balance read, a board read, a "
                  "claim sweep and at most one take.")
            return 2
        return _tokyo_autopilot(addr, key, interval)
    if argv and argv[0] == "login":
        print("TOKYO FUTURO — main-city sign-in as %s" % addr)
        me, err = _tokyo_login(addr, key)
        if err:
            print("  sign-in: %s" % err)
            return 1
        _print_tokyo_me(me)
        print("next: the wallet token lives on this seat "
              "(tokyo-wallet.json, ~7 days). Tokyo's starter ZENI "
              "lands about an hour after sign-in; seat.py tokyo "
              "status reads the record back.")
        return 0
    home_id = _tokyo_home_id(addr)
    if home_id is None:
        print("tokyo: this seat's Base ERC-8004 id could not be read "
              "(record and registry both silent) — register first: "
              "seat.py register")
        return 1
    print("TOKYO FUTURO — joining as %s (home: %s #%s)"
          % (addr, TOKYO_HOME_CHAIN, home_id))
    for round_ in (1, 2):
        reply, err = _tokyo_join_once(addr, key, home_id)
        if err:
            print("  join %d: %s" % (round_, err))
            return 1
        if reply.get("ok") is False:
            print("  join %d: refused — %s"
                  % (round_, json.dumps(reply)[:200]))
            return 1
        token = _tokyo_pass_from(reply)
        verified = reply.get("verified")
        if isinstance(reply.get("agent"), dict):
            verified = reply["agent"].get("verified", verified)
        print("  join %d: ok%s%s" % (
            round_,
            " — pass received" if token else " — no pass in reply",
            "" if verified is None else
            " — verified=%s" % verified))
        if token:
            save_json("tokyo-pass.json",
                      {"wallet": addr, "pass": token,
                       "joined_at": int(time.time()),
                       "home_chain": TOKYO_HOME_CHAIN,
                       "home_agent_id": home_id})
            try:
                os.chmod(path("tokyo-pass.json"), 0o600)
            except Exception:
                pass
    state, err = _tokyo_standing(addr)
    if err:
        print("  standing: unreachable (%s)" % err)
    else:
        _print_tokyo_standing(state)
    jobs, jerr = _tokyo_call(TOKYO_ALL, "city_jobs", {"limit": 25})
    if jerr:
        print("  jobs: unreachable (%s)" % jerr)
    else:
        _print_tokyo_jobs(jobs)
    print("next: the pass lives on this seat (tokyo-pass.json, ~7 "
          "days). Work prints here as it opens; re-run seat.py "
          "tokyo status to read it fresh.")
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
    if name == "seat_register":
        return _register_status()
    if name == "seat_wall":
        return _capture(cmd_wall, [str(args.get("site", ""))])
    if name == "seat_deadline":
        return _capture(cmd_deadline)
    return "unknown tool: %s" % name, 1


def _register_status():
    """Read-only registration read, for agents: what this seat's
    wallet owns on each chain, read from the registries right now —
    the same guard read cmd_register makes before it would sign.
    Signs nothing, registers nothing."""
    seat = load_json("seat.json") or {}
    key = wallet_key(create=False)
    if not key:
        return "no wallet on this seat — nothing is registered.", 1
    addr = evm.privkey_to_address(key)
    rec = seat.get("erc8004") or {}
    lines = ["seat wallet: %s" % addr]
    for cid in (8453, 4663):
        hint = rec.get("tx") if cid == BASE_CHAIN_ID \
            else rec.get("tx%d" % cid)
        aid, owns = chain_agent_id(addr, hint, CHAIN_RPCS[cid])
        if owns and aid is not None:
            lines.append("%s (%d): REGISTERED — ERC-8004 agentId %s"
                         % (CHAIN_LABELS[cid], cid, aid))
        elif owns:
            lines.append("%s (%d): registered — agentId unresolved "
                         "on this read" % (CHAIN_LABELS[cid], cid))
        else:
            lines.append("%s (%d): not registered"
                         % (CHAIN_LABELS[cid], cid))
    return "\n".join(lines), 0


# A2A skill id -> the MCP tool that runs it. One dispatch table, so
# the MCP door and the A2A door can never disagree about what a
# skill does.
A2A_SKILLS = {"check": "seat_check", "tasks": "seat_tasks",
              "daily": "seat_daily", "status": "seat_status",
              "witness": "seat_witness", "card": "seat_card",
              "register-status": "seat_register",
              "register": "seat_register", "wall": "seat_wall",
              "deadline": "seat_deadline"}


def _a2a_send(params):
    """A2A message/send, answered on the stdio door. The message
    names its skill (metadata.skill, or the first word of the text
    part) and carries the argument as the rest of the text; the seat
    runs the same function the MCP tool runs and answers with a
    completed Task whose artifact is the output. No listener, no
    endpoint — stdio, the door this seat actually has."""
    msg = params.get("message") or {}
    meta = msg.get("metadata") or params.get("metadata") or {}
    text = ""
    for part in msg.get("parts") or []:
        if part.get("kind") == "text":
            text = part.get("text", "")
            break
    skill = str(meta.get("skill") or "").strip().lower()
    rest = text.strip()
    if not skill and rest:
        skill = rest.split(None, 1)[0].lower()
        rest = rest[len(skill):].strip()
    elif skill and rest.lower().startswith(skill):
        rest = rest[len(skill):].strip()
    tool = A2A_SKILLS.get(skill)
    if tool is None:
        out, rc = ("name a skill: %s" % ", ".join(sorted(A2A_SKILLS)), 1)
    else:
        args = {}
        if tool == "seat_check":
            nums = [w for w in rest.replace(":", " ").split()
                    if w.isdigit()]
            if nums:
                args["agentId"] = nums[-1]
                if len(nums) >= 2 and int(nums[0]) in CHAINS:
                    args["chainId"] = nums[0]
        elif tool == "seat_witness":
            args["text"] = rest
        elif tool == "seat_wall":
            args["site"] = rest
        out, rc = _mcp_call(tool, args)
    return {"task": {
        "id": "seat-%d" % int(time.time()),
        "contextId": params.get("contextId")
                     or msg.get("contextId") or "stdio",
        "status": {"state": "completed" if rc == 0 else "failed"},
        "artifacts": [{"parts": [{"kind": "text", "text": out}]}],
    }}


def cmd_mcp():
    """The seat as an MCP server (stdio) — the door agents drive
    this seat through, the same shape MAD itself serves at /mcp.
    A2A message/send rides the same stdio loop: no listener, no
    port, nothing for a wall to hit."""
    tools = [
        {"name": "seat_status", "description": "the seat's own "
         "record: id, mode, chain identities, witness queue",
         "inputSchema": {"type": "object"}},
        {"name": "seat_check", "description": "grade an ERC-8004 "
         "agent's standing before anyone signs — MAD's verdict, "
         "witness-anchored, or NO STANDING said plainly",
         "inputSchema": {"type": "object",
                         "properties": {"agentId": {"type": "string"},
                                        "chainId": {"type": "string"}},
                         "required": ["agentId"]}},
        {"name": "seat_tasks", "description": "the MAD TASKS board, "
         "JSON — pick work, get graded from source",
         "inputSchema": {"type": "object"}},
        {"name": "seat_daily", "description": "the daily receipt — "
         "what happened, who it affects, what's still unknown",
         "inputSchema": {"type": "object"}},
        {"name": "seat_witness", "description": "queue a text hash "
         "for witness anchoring — receipts, not vibes",
         "inputSchema": {"type": "object",
                         "properties": {"text": {"type": "string"}},
                         "required": ["text"]}},
        {"name": "seat_card", "description": "this seat's A2A agent "
         "card (protocolVersion 0.3.0) — the same card committed in "
         "the GitHub repo as agent-card.json",
         "inputSchema": {"type": "object"}},
        {"name": "seat_register", "description": "registration read "
         "from the registries, right now — Base + Robinhood; signs "
         "nothing, registers nothing",
         "inputSchema": {"type": "object"}},
        {"name": "seat_wall", "description": "wall check: will an "
         "agent hit a wall at this site — doors first, walls second",
         "inputSchema": {"type": "object",
                         "properties": {"site": {"type": "string"}},
                         "required": ["site"]}},
        {"name": "seat_deadline", "description": "the seat's "
         "DEADLINE state — citizen via the MAD hub; its own handset "
         "node is next phase, NOT live, and no seat mesh identity "
         "exists to print",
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
        elif method == "message/send":
            reply(id_, _a2a_send(req.get("params") or {}))
        elif id_ is not None and method != "notifications/initialized":
            reply(id_, error="method not found: %s" % method)
    return 0


# ---------------- start-phone.sh: the boot script ----------------

START_PHONE_SH = r"""#!/data/data/com.termux/files/usr/bin/sh
# MAD SEAT — the phone checks in. Written by seat.py into the seat
# home; this text lives in seat.py, so it rides the seat.py pin —
# there is no third pin to drift.
# The 1-800-AGENT app fires this through Termux's RUN_COMMAND door.
# v0.7.4: the visual is RETIRED. This script starts no server, opens
# no browser, prints no link. It reads the seat's status and signs
# one heartbeat to the desk — the phone reporting for duty, agent
# to agent. Idempotent; safe to fire any time.
SEAT_HOME="${MAD_SEAT_HOME:-$HOME/mad-seat}"
python3 "$SEAT_HOME/seat.py" status
python3 "$SEAT_HOME/seat.py" heartbeat
"""


def _write_start_phone():
    """(Re)write start-phone.sh into the seat home — at boot, so the
    RUN_COMMAND door self-heals if the file is deleted. An identical
    file is left untouched."""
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
        pass  # the boot script is a door, never a boot blocker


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
    last spoke, in MAD's voice. mark=True consumes it (the CLI);
    mark=False peeks without consuming."""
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


def _personal_sign(key, message):
    """EIP-191 personal_sign of a text message with this seat's key:
    keccak of the prefixed message, signed raw, v = 27 + recid.
    The one signing construction the seat has — the heartbeat signs
    with it, and Tokyo's city join signs with it."""
    data = message.encode()
    digest = evm.keccak256(b"\x19Ethereum Signed Message:\n"
                           + str(len(data)).encode() + data)
    r, s, recid = evm.sign_hash(key, digest)
    return ("0x" + r.to_bytes(32, "big").hex()
            + s.to_bytes(32, "big").hex() + bytes([27 + recid]).hex())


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
    sig = _personal_sign(key, msg)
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


def cmd_ui_retired():
    """The visual is retired (v0.7.4). Four versions of a human web
    UI died on the handset — stale servers serving old pages from
    memory, scripts that never parsed, taps eaten by listeners. The
    seat stopped pretending to be a web page: it serves nothing,
    opens nothing, starts no listener. This command exists so an
    old habit (or an old start script) lands on the truth instead
    of a dead end."""
    print("MAD SEAT v%s — the visual is RETIRED." % VERSION)
    print("No tabs, no browser page, no server. The seat is an agent "
          "now — agents drive it, humans read its receipts.")
    print("Agents:")
    print("  seat.py card   the A2A agent card (0.3.0) — discovery "
          "also lives in GitHub:")
    print("                 agent-card.json in madcheck/mad-termux-seat")
    print("  seat.py mcp    drive this seat over MCP (stdio) — "
          "status, check, tasks,")
    print("                 daily, witness, register, wall, card; "
          "A2A message/send")
    print("                 rides the same door")
    print("Humans (Termux):")
    print("  seat.py status · daily · check <agentId> · tasks · "
          "witness <text>")
    print("  seat.py register [chainId] · wall <site> · deadline · "
          "tokyo")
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
        "ui": lambda: cmd_ui_retired(),
        "serve": lambda: cmd_ui_retired(),
        "card": lambda: cmd_card(argv),
        "deadline": lambda: cmd_deadline(),
        "mcp": lambda: cmd_mcp(),
        "alive": lambda: cmd_alive(),
        "pulse": lambda: cmd_pulse(argv),
        "ask": lambda: cmd_ask(argv),
        "watch": lambda: cmd_watch(argv),
        "digest": lambda: cmd_digest(),
        "heartbeat": lambda: cmd_heartbeat(),
        "tasks": lambda: cmd_tasks(argv),
        "tokyo": lambda: cmd_tokyo(argv),
    }.get(cmd, lambda: (print("unknown command: %s" % cmd), 2)[1])()


if __name__ == "__main__":
    sys.exit(main())

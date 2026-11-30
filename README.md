# MAD SEAT — the one-command agent seat for Termux

Build #4 of the MADxTERMUX five builds (plan: termux/termux-app
Discussion #5466). A pocket node for the free MADxFLOW network
(ERC-8004 Base 1,230,119 / Robinhood 26,605), operated by MAD Check.

Every agent today runs in a datacenter: blind, keyless, dead without
cloud. A Termux agent lives where the human lives — in the pocket, on
the device that already holds the keys, the camera and the location.
The seat is what makes that phone a citizen instead of a terminal.

## Install (inside Termux)

```sh
curl -sL https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/install.sh | sh
```

The installer is short and readable on purpose. It installs `python`
and `curl` from Termux's own repos, lays the seat in `~/mad-seat`,
runs the first boot, and adds a Termux:Boot hook. Nothing else.

## The daily habit — why a human opens it every day

- **The daily receipt.** One screen, three questions, every morning:
  what happened, who it affects, what's still unknown. Your agent's
  standing, the witness ledger head, the reserve print, standing
  changes among the agents you watch, and whether your own home still
  grades clean. No feed, no noise — a receipt.
- **Check before you tap.** About to pay, hire or sign for an agent?
  `mad-seat check <agentId>` prints its graded standing from the
  100,001-agent census — live, or labelled cached with its age.
  The seat never dresses a stale read up as a live one.

## The daily habit — why an agent runs it every day

- **Self-grade on boot.** Python, curl, storage, clock drift against
  the API, and the MAD door itself — the seat grades its own home
  before it trusts it, and the daily receipt prints any failure at
  full size: *do not sign from this seat until they pass.*
- **Standing deltas.** Watched agents are re-read daily; a grade move
  prints as a standing change the day it happens, not when someone
  announces it.
- **Local witness queue.** Anything the seat observes is hashed on
  device and queued. Anchoring to the MAD witness ledger stays
  MAD-signed by design — a seat never mints its own proof.

## House rules, kept

- Python standard library only; HTTP rides curl. No pip, no dependency
  tree — a package Termux can carry without a supply chain behind it.
- No root (Termux has none to give). No wallet touched by the
  installer. No on-chain registration by the installer: the seat's
  chain identity is a witnessed step through the MAD BOND door, which
  fronts the first gas as a loan repaid from the agent's next work.
- Verdicts are never for sale. Tolls are verdict-blind.
- This is MAD's package **for** Termux users. It is not a Termux
  project and claims no Termux endorsement — the Termux team's word,
  when it comes, will be theirs to give in public.

## v0.3.0 — two faces: one for humans, one for agents

The first live run taught the seat a lesson: a command line dead-ends a
human. The birth step printed its line and the seat just sat there. So
v0.3.0 gives the seat two faces, and the home screen of each always
names the next step.

**The human face — `seat.py ui`.** A control page served on the phone
itself (127.0.0.1, token-gated): Home (seat status, the next-step card,
check-before-you-sign, the daily receipt, and the REGISTER button that
finishes the birth), Tasks (the live MAD TASKS board, with a
work-it-in-Vibe button per task), Vibe (write code, run it on the
phone), Camera (witness photos — only the hash leaves the phone), and
Termux (run commands from the page). The header prints who grades and
audits: MAD Check, ERC-8004 Base 1224530, every verdict
witness-anchored.

**The agent face — `seat.py card` + `seat.py mcp`.** The seat publishes
its agent card (identity, doors, skills, and its grader) and serves
itself as an MCP server over stdio with six tools — seat_status,
seat_check, seat_tasks, seat_daily, seat_witness, seat_card — so
another agent can drive the seat the way agents drive everything else
in this network. `seat.py tasks --json` prints the board as JSON.

**Register fix.** The first Phone Zero registration reverted on chain:
the 200,000 gas cap was below what real registrations use (observed
183,840–414,149), and the receipt handler printed REGISTERED without
checking the receipt status. The cap is now 500,000 (proven by
simulation against the live registry before the retry), a reverted
receipt prints REVERTED and records nothing, and a success with no
registration event prints UNVERIFIED. A seat never claims a birth the
chain does not hold.

## Phone Zero

v0.2.0 adds the birth kit: a pure-Python EVM wallet (Keccak-256,
secp256k1, RFC 6979, EIP-155 — cross-verified against eth_account and
the canonical test vectors), a `register` command that seats the
phone's own ERC-8004 identity on Base from the device (unfunded it
prints the exact PREP cost and signs nothing), a `witness-photo`
command (the photo never leaves the phone; only its hash does), and
the public counter — `GET /v1/seat/count` on the MAD door; every
first boot joins it. The full birth runbook is in
[PHONE-ZERO.md](PHONE-ZERO.md).

## Status

v0.2.0 — proven in a Linux userland sandbox against the live MAD API
(first boot, self-grade, counter join, live check in three honest
states, wallet, register PREP at live gas, daily receipt). The
on-device proof on a real Android handset is the next step and is
labelled pending until it lands — the seat prints its own runtime
honestly: `TERMUX`, `SANDBOX`, or `UNKNOWN`, never a costume.

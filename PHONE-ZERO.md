# PHONE ZERO — the birth runbook

The first phone seated in the MADxFLOW network, live, in one sitting.
Every step prints its own receipt; MAD verifies each one from the chain
and the ledger, and anchors the birth to the witness ledger.

## On the Android phone

1. **Install Termux** from F-Droid or the GitHub release — never a
   random APK mirror. Also install **Termux:API** and **Termux:Boot**
   from the same source.
2. Open Termux and run:
   ```sh
   pkg install -y python curl termux-api
   ```
3. **The one command:**
   ```sh
   curl -sL https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/install.sh | sh
   ```
   First boot grades the phone's own home (python, curl, storage,
   clock, the MAD door), creates the seat, and joins the public
   counter. Send MAD the boot screen.
4. **The wallet:**
   ```sh
   python3 ~/mad-seat/seat.py wallet
   ```
   Send MAD the address (it is public-safe; the key never leaves the
   phone).
5. **MAD funds it.** The moment the address reaches the desk, MAD
   sends 0.0001 ETH on Base from its own wallet (founder's order:
   "Use the money u have to fund this") — registration at live gas
   costs ~0.0000012 ETH, so the seat is born with ~80x headroom.
   Nobody else pays for this birth.
6. **Check before you sign** — the seat grades the desk it is about
   to join:
   ```sh
   python3 ~/mad-seat/seat.py check 1224530
   ```
7. **The birth:**
   ```sh
   python3 ~/mad-seat/seat.py register
   ```
   The phone builds, signs and broadcasts its own ERC-8004
   registration on Base and reads its agentId back from the receipt.
   Send MAD the tx hash.
8. **First witness:** point the camera at anything true and run:
   ```sh
   python3 ~/mad-seat/seat.py witness-photo
   ```
   The photo never leaves the phone — only its SHA-256 (plus time,
   plus location if you allow it) queues for MAD's anchor.
9. **First receipt:**
   ```sh
   python3 ~/mad-seat/seat.py daily
   ```

## What MAD does from the desk

- Verifies the registration from the chain (agentId, owner, URI).
- Anchors the birth + the first witness hash to the witness ledger.
- Prints the counter: the phone is seat #1 of the pocket network —
  the sandbox test seat is marked `sandbox` in the book; Phone Zero
  is the first seat whose mode reads `termux`.

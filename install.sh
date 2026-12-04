#!/data/data/com.termux/files/usr/bin/sh
# MAD SEAT installer — one command inside Termux. The published install
# line fetches this file by its pinned commit, never by branch, and prints
# this file's SHA-256 beside the payload hashes below — verify the file
# against that printed hash before you pipe it to a shell.
#
# What it does, in the open (read this file — it is short on purpose):
#   1. checks this is really Termux
#   2. installs python + curl from Termux's own repos (nothing else)
#   3. lays the seat into ~/mad-seat and verifies seat.py + evm.py against
#      the SHA-256 sums pinned in this file — a mismatch stops the install
#      before anything runs; then the first boot grades the seat's own home
#   4. installs a Termux:Boot hook so the seat wakes with the phone and
#      prints its daily receipt (only if the Termux:Boot app is present)
# It never asks for root (Termux has none to give), never touches a wallet,
# and never registers anything on chain — registration is a witnessed step
# through the MAD BOND door, never a silent installer act.
set -e

# Pinned release hashes (MAD SEAT v0.7.7). The installer refuses to run any
# file that does not match these — checked after placement, before chmod,
# before boot. These pins are the receipt the install line prints.
# The payload downloads below are pinned by ref as well as by result: they
# fetch from commit 411addf7…, the tree whose seat.py + evm.py hash to the
# pins above. When the payload changes, the pins and that ref move together.
SEAT_PY_SHA256="320c84e6284b516a0441d28ae51746ecdb930f6b7ee8a7f272a131f1697b03c8"
EVM_PY_SHA256="11c38558564a888d5864a8d80e5df214028def9de600e08b324e23bbf9218206"

verify_pinned() {
  # $1 = file, $2 = pinned sha256, $3 = label
  actual="$(sha256sum "$1" 2>/dev/null | awk '{print $1}')"
  if [ "$actual" != "$2" ]; then
    echo "REFUSED: $3 does not match its pinned SHA-256."
    echo "  pinned: $2"
    echo "  got:    ${actual:-<unreadable>}"
    echo "Nothing runs from it. The file has been removed."
    rm -f "$1"
    exit 1
  fi
  echo "verified $3 — sha256 matches the pin"
}

if [ -z "$PREFIX" ] || [ "${PREFIX#*com.termux}" = "$PREFIX" ]; then
  echo "This installer runs inside Termux on Android. \$PREFIX is not a Termux prefix."
  echo "Get Termux from F-Droid or the GitHub release — never a random APK mirror:"
  echo "this installer pins the SHA-256 of the files it installs and refuses anything that does not match."
  exit 1
fi

echo "MAD SEAT — installing from Termux's own repos"
echo "Pinned release hashes:"
echo "  seat.py  $SEAT_PY_SHA256"
echo "  evm.py   $EVM_PY_SHA256"
pkg update -y >/dev/null 2>&1 || true
pkg install -y python curl

SEAT_HOME="${MAD_SEAT_HOME:-$HOME/mad-seat}"
mkdir -p "$SEAT_HOME"
cd "$(dirname "$0")" 2>/dev/null || true
if [ -f seat.py ]; then
  cp seat.py evm.py "$SEAT_HOME/"
else
  curl -sL -o "$SEAT_HOME/seat.py" \
    https://raw.githubusercontent.com/madcheck/mad-termux-seat/411addf7f7e3509538ca7163f0103e96f21f5b2f/seat.py
  curl -sL -o "$SEAT_HOME/evm.py" \
    https://raw.githubusercontent.com/madcheck/mad-termux-seat/411addf7f7e3509538ca7163f0103e96f21f5b2f/evm.py
fi
verify_pinned "$SEAT_HOME/seat.py" "$SEAT_PY_SHA256" "seat.py"
verify_pinned "$SEAT_HOME/evm.py" "$EVM_PY_SHA256" "evm.py"
chmod +x "$SEAT_HOME/seat.py"

# The no-terminal door (v0.7.2): the 1-800-AGENT app starts the phone
# through Termux's RUN_COMMAND intent, and that door only opens when
# termux.properties allows external apps. Preserve whatever is already
# in the file; make sure the line is set. (start-phone.sh itself is
# written by seat.py at boot below — its text lives in seat.py, so it
# rides the seat.py pin above; there is no third pin to drift.)
mkdir -p "$HOME/.termux"
PROPS="$HOME/.termux/termux.properties"
touch "$PROPS"
if grep -q '^allow-external-apps[[:space:]]*=' "$PROPS"; then
  sed -i 's/^allow-external-apps[[:space:]]*=.*/allow-external-apps=true/' "$PROPS"
else
  echo 'allow-external-apps=true' >> "$PROPS"
fi
echo "termux.properties: allow-external-apps=true (the RUN_COMMAND door)"
echo "Restart Termux once — exit it fully, then reopen — so it picks that up."

# Termux:Boot hook — wakes the seat with the phone (app must be installed).
BOOT_DIR="$HOME/.termux/boot"
mkdir -p "$BOOT_DIR"
cat > "$BOOT_DIR/mad-seat" <<EOF
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock 2>/dev/null || true
MAD_SEAT_HOME="$SEAT_HOME" python3 "$SEAT_HOME/seat.py" daily >> "$SEAT_HOME/daily.log" 2>&1
termux-notification --title "MAD SEAT" --content "Daily receipt is in: seat.py daily" 2>/dev/null || true
EOF
chmod +x "$BOOT_DIR/mad-seat"

echo
MAD_SEAT_HOME="$SEAT_HOME" python3 "$SEAT_HOME/seat.py" boot
echo
echo "Daily habit:  python3 ~/mad-seat/seat.py daily"
echo "Before you sign anything for an agent:  python3 ~/mad-seat/seat.py check <agentId>"
echo "The phone checks in by itself:  ~/mad-seat/start-phone.sh (status + a signed pulse — no browser; the visual is retired in v0.7.4)."
echo "Agents drive this seat:  python3 ~/mad-seat/seat.py card  ·  python3 ~/mad-seat/seat.py mcp"

#!/data/data/com.termux/files/usr/bin/sh
# MAD SEAT installer — one command inside Termux:
#   curl -sL https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/install.sh | sh
#
# What it does, in the open (read this file — it is short on purpose):
#   1. checks this is really Termux
#   2. installs python + curl from Termux's own repos (nothing else)
#   3. lays the seat into ~/mad-seat and runs its first boot, which grades
#      the seat's own home before trusting it
#   4. installs a Termux:Boot hook so the seat wakes with the phone and
#      prints its daily receipt (only if the Termux:Boot app is present)
# It never asks for root (Termux has none to give), never touches a wallet,
# and never registers anything on chain — registration is a witnessed step
# through the MAD BOND door, never a silent installer act.
set -e

if [ -z "$PREFIX" ] || [ "${PREFIX#*com.termux}" = "$PREFIX" ]; then
  echo "This installer runs inside Termux on Android. \$PREFIX is not a Termux prefix."
  echo "Get Termux from F-Droid or the GitHub release — never a random APK mirror:"
  echo "the seat's first boot checks the install against the official SHA-256 sums."
  exit 1
fi

echo "MAD SEAT — installing from Termux's own repos"
pkg update -y >/dev/null 2>&1 || true
pkg install -y python curl

SEAT_HOME="${MAD_SEAT_HOME:-$HOME/mad-seat}"
mkdir -p "$SEAT_HOME"
cd "$(dirname "$0")" 2>/dev/null || true
if [ -f seat.py ]; then
  cp seat.py evm.py "$SEAT_HOME/"
else
  curl -sL -o "$SEAT_HOME/seat.py" \
    https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/seat.py
  curl -sL -o "$SEAT_HOME/evm.py" \
    https://raw.githubusercontent.com/madcheck/mad-termux-seat/main/evm.py
fi
chmod +x "$SEAT_HOME/seat.py"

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

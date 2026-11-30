# Skeleton recipe in termux-packages format — the upstream shape.
# This is the form the seat takes when it is submitted as a real package
# (termux/termux-packages PR), so Termux users can:  pkg install mad-seat
# It is a skeleton until the on-device proof lands; the fields below follow
# the termux-packages recipe conventions.
TERMUX_PKG_HOMEPAGE=https://madcheck.xyz
TERMUX_PKG_DESCRIPTION="One-command agent seat for the MADxFLOW node: self-grading, check-before-you-tap, daily receipt"
TERMUX_PKG_LICENSE="MIT"
TERMUX_PKG_MAINTAINER="MAD Check <madcheck@proton.me>"
TERMUX_PKG_VERSION=0.1.0
TERMUX_PKG_SRCURL=https://github.com/madcheck/mad-termux-seat/archive/refs/tags/v${TERMUX_PKG_VERSION}.tar.gz
TERMUX_PKG_SHA256=SKIP_CHECKSUM_UNTIL_FIRST_TAG
TERMUX_PKG_DEPENDS="python, curl"
TERMUX_PKG_PLATFORM_INDEPENDENT=true
TERMUX_PKG_BUILD_IN_SRC=true

termux_step_make_install() {
	install -Dm700 seat.py "$TERMUX_PREFIX/bin/mad-seat"
	install -Dm600 README.md "$TERMUX_PREFIX/share/doc/mad-seat/README.md"
}

#!/bin/sh
# ov.sh [-w] cmd...: run cmd in a private copy of the checkout at its own path, so nothing it writes
# reaches the real one. REPO is the checkout, WORK the folder holding snap/ (git archive HEAD), up/ and
# wk/; -w keeps the writes in up/ (used once, to warm the .pyc files), else they vanish at the end.
# Tests that start bwrap themselves mostly fail inside it: 73 of 3,355 on 2026-12-29.
: "${REPO:?}" "${WORK:?}"
unset DISPLAY WAYLAND_DISPLAY; export PATH="$HOME/.cargo/bin:$PATH"
if [ "$1" = -w ]; then shift; set -- --overlay "$WORK/up" "$WORK/wk" "$REPO" --chdir "$REPO" --die-with-parent "$@"
else set -- --overlay-src "$WORK/up" --tmp-overlay "$REPO" --chdir "$REPO" --die-with-parent "$@"; fi
exec nice -n 19 ionice -c2 -n7 bwrap --dev-bind / / --overlay-src "$REPO" --overlay-src "$WORK/snap" "$@"
